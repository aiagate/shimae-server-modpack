"""Inspect JVM payload registrations without loading classes or running bytecode."""

import io
import re
from collections import deque
from dataclasses import dataclass
from enum import IntEnum
from typing import BinaryIO
from zipfile import ZipFile, ZipInfo

EVENT = b'net/neoforged/neoforge/network/event/RegisterPayloadHandlersEvent'
REGISTRAR = b'net/neoforged/neoforge/network/registration/PayloadRegistrar'
WRAPPERS = (
    b'dev/architectury/networking/NetworkManager',
    b'net/blay09/mods/balm/api/network/BalmNetworking',
    b'net/fabricmc/fabric/api/networking/v1/PayloadTypeRegistry',
    b'net/minecraftforge/network/ChannelBuilder',
    b'net/minecraftforge/network/NetworkRegistry',
    b'net/neoforged/neoforge/network/registration/NetworkRegistry',
)
REGISTRAR_TYPE = b'L' + REGISTRAR + b';'
REGISTRATIONS = {
    phase + direction
    for phase in (b'play', b'configuration', b'common')
    for direction in (b'ToClient', b'ToServer', b'Bidirectional')
}
NEOFORGE_APIS = (EVENT, REGISTRAR)
TYPE = re.compile(rb'\[*(?:[BCDFIJSZ]|L[^;]+;)')
Member = tuple[bytes, bytes, bytes]
OPERAND_SIZES = {
    **dict.fromkeys((0x10, 0x12, *range(0x15, 0x1A), *range(0x36, 0x3B), 0xA9, 0xBC), 1),
    **dict.fromkeys((0x11, 0x13, 0x14, 0x84, *range(0x99, 0xA9), *range(0xB2, 0xB9),
                     0xBB, 0xBD, 0xC0, 0xC1, 0xC6, 0xC7), 2),
    **dict.fromkeys((0xB9, 0xBA, 0xC8, 0xC9), 4),
    0xC5: 3,
}


class Network(IntEnum):
    NONE = 0
    OPTIONAL = 1
    AMBIGUOUS = 2
    REQUIRED = 3


def read_entry(archive: ZipFile, entry: str | ZipInfo, limit=2 * 1024**2) -> bytes:
    info = archive.getinfo(entry) if isinstance(entry, str) else entry
    if info.file_size > limit:
        raise ValueError(f'Oversized archive entry: {info.filename}')
    return archive.read(info)


class Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def take(self, count: int) -> bytes:
        end = self.pos + count
        if end > len(self.data):
            raise ValueError('Truncated class data')
        value = self.data[self.pos:end]
        self.pos = end
        return value

    def number(self, count=2, *, signed=False) -> int:
        return int.from_bytes(self.take(count), 'big', signed=signed)

    def attributes(self):
        for _ in range(self.number()):
            name = self.number()
            yield name, self.take(self.number(4))


class Pool:
    def __init__(self, reader: Reader):
        count = reader.number()
        self.entries: dict[int, tuple[int, bytes]] = {}
        index = 1
        while index < count:
            tag = reader.number(1)
            size = {3: 4, 4: 4, 5: 8, 6: 8, 7: 2, 8: 2, 9: 4, 10: 4, 11: 4, 12: 4,
                    15: 3, 16: 2, 17: 4, 18: 4, 19: 2, 20: 2}.get(tag)
            if tag == 1:
                size = reader.number()
            if size is None:
                raise ValueError(f'Unsupported JVM constant pool tag: {tag}')
            self.entries[index] = tag, reader.take(size)
            index += 2 if tag in (5, 6) else 1

    def utf8(self, index: int) -> bytes:
        return self.entries[index][1]

    def class_name(self, index: int) -> bytes:
        return self.utf8(int.from_bytes(self.entries[index][1], 'big'))

    def name_type(self, index: int) -> tuple[bytes, bytes]:
        entry = Reader(self.entries[index][1])
        return self.utf8(entry.number()), self.utf8(entry.number())

    def member(self, index: int) -> Member:
        tag, data = self.entries[index]
        entry = Reader(data)
        owner_index = entry.number()
        owner = b'' if tag in (17, 18) else self.class_name(owner_index)
        name, descriptor = self.name_type(entry.number())
        return owner, name, descriptor


def instruction_stream(code: bytes):
    # JVMS fixed operand lengths. Switch padding is relative to the code array.
    reader = Reader(code)
    while reader.pos < len(code):
        offset = reader.pos
        opcode = reader.number(1)
        if opcode in (0xAA, 0xAB):
            reader.take(-reader.pos % 4)
            reader.take(4)  # default target
            if opcode == 0xAA:
                low, high = reader.number(4, signed=True), reader.number(4, signed=True)
                count, size = high - low + 1, 4
            else:
                count, size = reader.number(4, signed=True), 8
            if count < 0:
                raise ValueError('Invalid JVM switch')
            reader.take(count * size)
        elif opcode == 0xC4:
            wide = reader.number(1)
            reader.take(4 if wide == 0x84 else 2)
        else:
            reader.take(OPERAND_SIZES.get(opcode, 0))
        yield offset, opcode, code[offset + 1:reader.pos], reader.pos


def api_call(member: Member) -> bytes | None:
    owner, name, descriptor = member
    if owner == EVENT and name == b'registrar' and descriptor.endswith(b')' + REGISTRAR_TYPE):
        return b'new'
    if owner != REGISTRAR:
        return None
    if name == b'optional' and descriptor == b'()' + REGISTRAR_TYPE:
        return b'optional'
    if ((name == b'versioned' and descriptor == b'(Ljava/lang/String;)' + REGISTRAR_TYPE)
            or (name == b'executesOn' and descriptor ==
                b'(Lnet/neoforged/neoforge/network/registration/HandlerThread;)' + REGISTRAR_TYPE)):
        return b'copy'
    if name in REGISTRATIONS:
        return b'register'
    return None


def slots(descriptor: bytes) -> int:
    return 2 if descriptor in (b'J', b'D') else int(descriptor != b'V')


def signature(descriptor: bytes) -> tuple[int, int]:
    args, result = descriptor[1:].split(b')', 1)
    return sum(map(slots, TYPE.findall(args))), slots(result)


# Each operand stack slot or reference local records registrar provenance.
# An unknown value includes values loaded from fields and returned by other methods.
UNKNOWN, FRESH, OPTIONAL = 1, 2, 4


class Unproven(Exception):
    """A method uses a JVM construct outside the data flow proof."""


def trace(opcode, args, stack, locals_, pool, call, evidence, offset):
    def pop(count):
        if count > len(stack):
            raise Unproven
        if count:
            del stack[-count:]

    if 0xB6 <= opcode <= 0xBA:  # invokes, including invokedynamic
        member = pool.member(int.from_bytes(args[:2], 'big'))
        consumed, produced = signature(member[2])
        receiver = UNKNOWN
        if opcode not in (0xB8, 0xBA):
            consumed += 1
            if consumed > len(stack):
                raise Unproven
            receiver = stack[-consumed]
        pop(consumed)
        result = UNKNOWN
        if call == b'new':
            result = FRESH
        elif call == b'optional':
            # optional() returns a new registrar. It never changes the receiver.
            result = receiver & UNKNOWN
            if receiver & (FRESH | OPTIONAL):
                result |= OPTIONAL
        elif call == b'copy' or (call == b'register' and member[2].endswith(b')' + REGISTRAR_TYPE)):
            result = receiver
        if call == b'register':
            if receiver & FRESH:
                evidence[offset] = Network.REQUIRED
            elif receiver & UNKNOWN:
                evidence[offset] = Network.AMBIGUOUS
            else:
                evidence[offset] = Network.OPTIONAL
        stack.extend([result] * produced)
    elif 0xB2 <= opcode <= 0xB5:  # fields
        _, _, descriptor = pool.member(int.from_bytes(args, 'big'))
        width = slots(descriptor)
        pop((width if opcode in (0xB3, 0xB5) else 0) + (opcode >= 0xB4))
        if opcode in (0xB2, 0xB4):
            stack.extend([UNKNOWN] * width)
    elif opcode == 0x19 or 0x2A <= opcode <= 0x2D:  # aload
        index = int.from_bytes(args, 'big') if opcode == 0x19 else opcode - 0x2A
        stack.append(locals_.get(index, UNKNOWN))
    elif opcode == 0x3A or 0x4B <= opcode <= 0x4E:  # astore
        index = int.from_bytes(args, 'big') if opcode == 0x3A else opcode - 0x4B
        if not stack:
            raise Unproven
        value = stack.pop()
        if value == UNKNOWN:
            locals_.pop(index, None)
        else:
            locals_[index] = value
    elif 0x15 <= opcode <= 0x18 or 0x1A <= opcode <= 0x29:  # primitive loads
        kind = opcode - 0x15 if opcode < 0x1A else (opcode - 0x1A) // 4
        stack.extend([UNKNOWN] * (2 if kind in (1, 3) else 1))
    elif 0x36 <= opcode <= 0x39 or 0x3B <= opcode <= 0x4A:  # primitive stores
        if opcode < 0x3B:
            kind, index = opcode - 0x36, int.from_bytes(args, 'big')
        else:
            kind, index = divmod(opcode - 0x3B, 4)
        width = 2 if kind in (1, 3) else 1
        pop(width)
        for slot in range(index, index + width):
            locals_.pop(slot, None)
    elif opcode == 0x84:  # iinc
        locals_.pop(int.from_bytes(args[:len(args) // 2], 'big'), None)
    elif 0x01 <= opcode <= 0x14 or opcode == 0xBB:  # constants and new
        width = 2 if opcode in (0x09, 0x0A, 0x0E, 0x0F, 0x14) else 1
        stack.extend([UNKNOWN] * width)
    elif opcode in (0x57, 0x58):  # pop, pop2
        pop(opcode - 0x56)
    elif 0x59 <= opcode <= 0x5F:  # dup variants and swap, expressed in JVM slots
        if opcode == 0x5F:
            if len(stack) < 2:
                raise Unproven
            stack[-2:] = stack[-2:][::-1]
        else:
            width, below = (1 + (opcode >= 0x5C), (opcode - 0x59) % 3)
            if len(stack) < width + below:
                raise Unproven
            stack[len(stack) - width - below:len(stack) - width] = stack[-width:]
    elif opcode in (0xBC, 0xBD, 0xBE, 0xC1):  # arrays, arraylength, instanceof
        pop(1)
        stack.append(UNKNOWN)
    elif 0x99 <= opcode <= 0xA6 or opcode in (0xAA, 0xAB, 0xC6, 0xC7):
        pop(2 if 0x9F <= opcode <= 0xA6 else 1)
    elif opcode not in (0x00, 0xA7, *range(0xAC, 0xB2), 0xBF, 0xC0, 0xC8):
        # Unsupported instructions must never let a registration pass as optional.
        raise Unproven


def successors(code, offset, opcode, args, end):
    if opcode in (0xAA, 0xAB):
        table = Reader(code[offset + 1 + (-(offset + 1) % 4):end])
        default = table.number(4, signed=True)
        if opcode == 0xAA:
            low, high = table.number(4, signed=True), table.number(4, signed=True)
            targets = (offset + table.number(4, signed=True) for _ in range(high - low + 1))
        else:
            count = table.number(4)
            targets = (offset + int.from_bytes(table.take(8)[4:], 'big', signed=True) for _ in range(count))
        return (offset + default, *targets)
    if 0x99 <= opcode <= 0xA7 or opcode in (0xC6, 0xC7, 0xC8):
        target = offset + int.from_bytes(args, 'big', signed=True)
        return (target,) if opcode in (0xA7, 0xC8) else (target, end)
    if 0xAC <= opcode <= 0xB1 or opcode == 0xBF:
        return ()
    return (end,)


def registration_status(code, instructions, calls, pool, has_handlers):
    registrations = {offset for offset, call in calls.items() if call == b'register'}
    if not registrations or has_handlers:
        return Network.AMBIGUOUS

    # Retain frames only at block entries and union the possible values at
    # joins. Every incoming value must be optional to prove an optional call.
    blocks = {0}
    instructions_edges = {}
    for offset, (opcode, args, end) in instructions.items():
        edges = successors(code, offset, opcode, args, end)
        instructions_edges[offset] = edges
        if edges != (end,):
            blocks.update(edges)
            blocks.add(end)
    frames = {0: ((), {})}
    queue = deque([0])
    evidence = {}
    budget = 2**20
    while queue:
        offset = queue.popleft()
        saved_stack, saved_locals = frames[offset]
        stack, locals_ = list(saved_stack), saved_locals.copy()
        while True:
            # Bound work and stored frames even for adversarial control flow.
            budget -= 1 + len(stack) + len(locals_)
            if budget < 0:
                return Network.AMBIGUOUS
            if offset not in instructions:
                raise ValueError('Invalid JVM branch target')
            opcode, args, end = instructions[offset]
            try:
                if opcode == 0xC4:
                    trace(args[0], args[1:], stack, locals_, pool, None, evidence, offset)
                else:
                    trace(opcode, args, stack, locals_, pool, calls.get(offset), evidence, offset)
            except Unproven:
                return Network.AMBIGUOUS
            edges = instructions_edges[offset]
            if edges != (end,) or end in blocks:
                break
            offset = end
        budget -= len(edges) * (1 + len(stack) + len(locals_))
        if budget < 0:
            return Network.AMBIGUOUS
        for target in edges:
            merged_stack, merged_locals = tuple(stack), locals_
            if target in frames:
                old_stack, old_locals = frames[target]
                if len(old_stack) != len(stack):
                    raise ValueError('Inconsistent JVM stack at branch target')
                merged_stack = tuple(old | new for old, new in zip(old_stack, stack))
                merged_locals = {i: old_locals.get(i, UNKNOWN) | locals_.get(i, UNKNOWN)
                                 for i in old_locals.keys() | locals_.keys()}
            frame = merged_stack, merged_locals
            if frames.get(target) != frame:
                frames[target] = frame
                queue.append(target)
    return max(evidence.get(offset, Network.AMBIGUOUS) for offset in registrations)


def event_forwarder(member: Member) -> bool:
    # A typed call that hands off event handling can be checked against the
    # exact target in this archive. Registrar factories and fields stay unproven.
    return member[0] not in (EVENT, REGISTRAR) and member[2] == b'(L' + EVENT + b';)V'


def references_registrar_or_event(*parts: bytes) -> bool:
    return any(api in part for api in NEOFORGE_APIS for part in parts)


@dataclass
class ClassNetwork:
    status: Network
    handlers: set[Member]
    forwards: set[Member]


def class_network(data: bytes) -> ClassNetwork:
    if data[:4] != b'\xca\xfe\xba\xbe':
        raise ValueError('Invalid JVM class header')
    # All relevant internal names are ASCII, including in modified UTF-8.
    if not any(name in data for name in (*NEOFORGE_APIS, *WRAPPERS)):
        return ClassNetwork(Network.NONE, set(), set())
    reader = Reader(data)
    reader.take(8)
    pool = Pool(reader)
    reader.number()  # access flags
    owner = pool.class_name(reader.number())
    reader.number()  # superclass
    reader.take(2 * reader.number())  # interfaces

    status = Network.NONE
    handlers: set[Member] = set()
    forwards: set[Member] = set()
    consumed: set[int] = set()
    for _ in range(reader.number()):  # fields
        reader.take(4)  # access and name
        descriptor = pool.utf8(reader.number())
        if references_registrar_or_event(descriptor):
            status = Network.AMBIGUOUS
        list(reader.attributes())

    for _ in range(reader.number()):
        reader.number()  # access flags
        name, descriptor = pool.utf8(reader.number()), pool.utf8(reader.number())
        method = owner, name, descriptor
        direct = {}
        delegated = set()
        result = Network.NONE
        for attribute_name, body in reader.attributes():
            if pool.utf8(attribute_name) != b'Code':
                continue
            attribute = Reader(body)
            attribute.take(4)  # max stack and locals
            size = attribute.number(4)
            if not 0 < size < 65536:
                raise ValueError('Invalid JVM code length')
            code = attribute.take(size)
            has_handlers = bool(attribute.number())
            instructions = {}
            for offset, opcode, args, end in instruction_stream(code):
                instructions[offset] = opcode, args, end
                if opcode in (0x12, 0x13, 0xBB, 0xBD, 0xC5):  # class literal, new, or array of API type
                    index = int.from_bytes(args[:2], 'big')
                    if pool.entries[index][0] == 7 and references_registrar_or_event(pool.class_name(index)):
                        status = max(status, Network.AMBIGUOUS)
                if not 0xB6 <= opcode <= 0xB9:
                    continue
                index = int.from_bytes(args[:2], 'big')
                called = pool.member(index)
                operation = api_call(called)
                if operation is not None and opcode == 0xB6:
                    direct[offset] = operation
                    consumed.add(index)
                elif event_forwarder(called):
                    delegated.add(called)
                    consumed.add(index)
            if direct:
                result = registration_status(code, instructions, direct, pool, has_handlers)
        if event_forwarder(method) and (direct or delegated):
            handlers.add(method)
        elif references_registrar_or_event(descriptor):
            status = max(status, Network.AMBIGUOUS)
        forwards.update(delegated)
        status = max(status, result)

    for index, (tag, value) in pool.entries.items():
        if tag == 1 and any(wrapper == value or b'L' + wrapper + b';' in value or wrapper + b'$' in value
                            for wrapper in WRAPPERS):
            status = max(status, Network.AMBIGUOUS)
        if tag == 15:  # bootstrap or ldc method handle
            target = int.from_bytes(value[1:], 'big')
            member = pool.member(target)
            if event_forwarder(member):
                forwards.add(member)
                consumed.add(target)
            elif references_registrar_or_event(*member):
                status = max(status, Network.AMBIGUOUS)
        if tag in (9, 10, 11) and index not in consumed:
            member = pool.member(index)
            if event_forwarder(member):
                forwards.add(member)
            elif references_registrar_or_event(*member):
                status = max(status, Network.AMBIGUOUS)
        if tag in (17, 18) and references_registrar_or_event(pool.member(index)[2]):
            status = max(status, Network.AMBIGUOUS)

    if status == Network.NONE and not forwards:
        # A reference with no recognizable invocation is still unproven.
        status = Network.AMBIGUOUS
    return ClassNetwork(status, handlers, forwards)


def inspect_network(stream: BinaryIO, depth=0) -> Network:
    if depth > 8:
        raise ValueError('Nested JAR depth exceeds limit')
    status = Network.NONE
    handlers: set[Member] = set()
    forwards: set[Member] = set()
    with ZipFile(stream) as archive:
        for entry in archive.infolist():
            if entry.filename.endswith('.class'):
                found = class_network(read_entry(archive, entry))
                status = max(status, found.status)
                handlers.update(found.handlers)
                forwards.update(found.forwards)
            elif entry.filename.lower().endswith('.jar') and not entry.is_dir():
                nested = read_entry(archive, entry, 128 * 1024**2)
                status = max(status, inspect_network(io.BytesIO(nested), depth + 1))
    if forwards - handlers or (forwards and status == Network.NONE):
        status = max(status, Network.AMBIGUOUS)
    return status
