package com.shimae.hollowmarchfix;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.IOException;
import java.io.InputStream;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.neoforged.neoforge.event.tick.PlayerTickEvent;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.MethodNode;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

class MixinTargetTest {
    @ParameterizedTest
    @CsvSource({
        "SeaObeliskBlock, SeaObeliskLogic, true",
        "TravelerObeliskBlock, TravelerObeliskLogic, true",
        "LevitationObeliskBlock, LevitationLogic, false"
    })
    void exactTargetsAndMixinSelectorsMatchPinnedHollowmarch(String block, String logic, boolean throttled)
        throws ReflectiveOperationException, IOException {
        ClassLoader loader = getClass().getClassLoader();
        Class<?> target = Class.forName("com.overyourhead.hollowmarch.common.block.obelisk." + block + "$" + logic,
            false, loader);
        Method tick = target.getDeclaredMethod("onPlayerTick", PlayerTickEvent.Post.class);
        Method scan = target.getDeclaredMethod("isPlayerInRadius", Level.class, Player.class, int.class);
        assertEquals(Modifier.PUBLIC | Modifier.STATIC, tick.getModifiers());
        assertEquals(void.class, tick.getReturnType());
        assertEquals(Modifier.PRIVATE | Modifier.STATIC, scan.getModifiers());
        assertEquals(boolean.class, scan.getReturnType());

        String mixinPath = "com/shimae/hollowmarchfix/mixin/" + logic + "Mixin.class";
        ClassNode mixin = readClass(mixinPath, ClassReader.SKIP_CODE);
        AnnotationNode targetAnnotation = annotation(mixin.invisibleAnnotations, Mixin.class);
        assertEquals(List.of(Type.getType(target)), value(targetAnnotation, "value"));
        assertEquals(false, value(targetAnnotation, "remap"));

        Set<String> selectors = new HashSet<>();
        String tickSelector = tick.getName() + Type.getMethodDescriptor(tick);
        String scanSelector = scan.getName() + Type.getMethodDescriptor(scan);
        for (MethodNode handler : mixin.methods) {
            if (handler.visibleAnnotations == null) {
                continue;
            }
            AnnotationNode injection = annotation(handler.visibleAnnotations, Inject.class);
            assertEquals(false, value(injection, "remap"));
            assertEquals(true, value(injection, "cancellable"));
            List<?> points = (List<?>) value(injection, "at");
            assertEquals(1, points.size());
            assertEquals("HEAD", value((AnnotationNode) points.getFirst(), "value"));

            List<?> methods = (List<?>) value(injection, "method");
            assertEquals(1, methods.size());
            String selector = (String) methods.getFirst();
            assertTrue(selectors.add(selector), selector);
            assertEquals(Modifier.PRIVATE | Modifier.STATIC, handler.access);
            String handlerDescriptor = selector.equals(tickSelector)
                ? Type.getMethodDescriptor(Type.VOID_TYPE, Type.getType(PlayerTickEvent.Post.class),
                    Type.getType(CallbackInfo.class))
                : Type.getMethodDescriptor(Type.VOID_TYPE, Type.getType(Level.class), Type.getType(Player.class),
                    Type.INT_TYPE, Type.getType(CallbackInfoReturnable.class));
            assertEquals(handlerDescriptor, handler.desc);
        }
        assertEquals(throttled ? Set.of(tickSelector, scanSelector) : Set.of(scanSelector), selectors);
    }

    private static ClassNode readClass(String path, int flags) throws IOException {
        ClassNode node = new ClassNode();
        try (InputStream bytes = MixinTargetTest.class.getClassLoader().getResourceAsStream(path)) {
            assertNotNull(bytes, path);
            new ClassReader(bytes).accept(node, flags);
        }
        return node;
    }

    private static AnnotationNode annotation(List<AnnotationNode> annotations, Class<?> annotationClass) {
        return annotations.stream()
            .filter(node -> node.desc.equals(Type.getDescriptor(annotationClass)))
            .findFirst()
            .orElseThrow();
    }

    private static Object value(AnnotationNode annotation, String key) {
        int index = annotation.values.indexOf(key);
        assertTrue(index >= 0, key);
        return annotation.values.get(index + 1);
    }
}
