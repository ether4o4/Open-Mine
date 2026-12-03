package com.openmine

import com.openmine.vault.VaultIndexController
import com.openmine.vault.VaultStats
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.first
import org.junit.Assert.*
import org.junit.Test
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicReference

class VaultIndexControllerTest {
    @Test fun savedSelectionStartsOnceAndCompletesWithoutAScreenCollector() = runBlocking {
        val lifetime = SupervisorJob()
        val started = CountDownLatch(1)
        val release = CountDownLatch(1)
        val calls = AtomicInteger()
        val controller = VaultIndexController(CoroutineScope(lifetime + Dispatchers.Default)) { id, progress, check ->
            assertEquals("saved-folder", id)
            calls.incrementAndGet()
            started.countDown()
            check()
            progress(1, 3)
            release.await()
            check()
            VaultStats(3, 2, 1, 0)
        }
        try {
            controller.ensureIndexed("saved-folder")
            assertTrue(started.await(5, TimeUnit.SECONDS))
            controller.ensureIndexed("saved-folder")
            assertEquals(1, calls.get())
            assertTrue(controller.state.value.running)
            release.countDown()
            val ready = withTimeout(5_000) { controller.state.first { it.ready } }
            assertEquals("saved-folder", ready.selectionId)
            assertEquals(3, ready.processed)
            assertFalse(ready.running)
            controller.ensureIndexed("saved-folder")
            assertEquals(1, calls.get())
        } finally {
            release.countDown()
            lifetime.cancelAndJoin()
        }
    }

    @Test fun stopKeepsSelectionAndExplicitRefreshResumes() = runBlocking {
        val lifetime = SupervisorJob()
        val started = CountDownLatch(1)
        val finished = CountDownLatch(1)
        val calls = AtomicInteger()
        val controller = VaultIndexController(CoroutineScope(lifetime + Dispatchers.Default)) { _, _, check ->
            if (calls.incrementAndGet() == 1) {
                started.countDown()
                try { CountDownLatch(1).await() } finally { finished.countDown() }
            }
            check()
            VaultStats(2, 2, 0, 0)
        }
        try {
            controller.ensureIndexed("folder")
            assertTrue(started.await(5, TimeUnit.SECONDS))
            controller.stop()
            assertTrue(finished.await(5, TimeUnit.SECONDS))
            assertEquals("folder", controller.state.value.selectionId)
            assertFalse(controller.state.value.ready)
            assertFalse(controller.state.value.running)
            controller.ensureIndexed("folder")
            assertEquals("Opening the panel must not undo an explicit Stop", 1, calls.get())
            controller.refresh("folder")
            val ready = withTimeout(5_000) { controller.state.first { it.ready } }
            assertEquals(2, calls.get())
            assertEquals(2, ready.processed)
        } finally {
            lifetime.cancelAndJoin()
        }
    }

    @Test fun replacingFolderRejectsLateProgressAndCompletion() = runBlocking {
        val lifetime = SupervisorJob()
        val started = CountDownLatch(1)
        val lateProgress = AtomicReference<((Int, Int) -> Unit)>()
        val controller = VaultIndexController(CoroutineScope(lifetime + Dispatchers.Default)) { id, progress, _ ->
            if (id == "old-folder") {
                lateProgress.set(progress)
                started.countDown()
                try { CountDownLatch(1).await() } catch (_: InterruptedException) {
                    // A provider can return after cancellation; it cannot overwrite the new selection.
                    progress(99, 99)
                }
                VaultStats(99, 99, 0, 0)
            } else VaultStats(2, 2, 0, 0)
        }
        try {
            controller.ensureIndexed("old-folder")
            assertTrue(started.await(5, TimeUnit.SECONDS))
            controller.ensureIndexed("new-folder")
            val ready = withTimeout(5_000) { controller.state.first { it.ready && it.selectionId == "new-folder" } }
            lateProgress.get().invoke(99, 99)
            assertEquals(ready, controller.state.value)
            assertEquals(2, ready.processed)
        } finally {
            lifetime.cancelAndJoin()
        }
    }

    @Test fun permissionFailureStaysUnavailableUntilSuccessfulRetry() = runBlocking {
        val lifetime = SupervisorJob()
        val calls = AtomicInteger()
        val controller = VaultIndexController(CoroutineScope(lifetime + Dispatchers.Default)) { _, _, check ->
            check()
            if (calls.incrementAndGet() == 1) throw SecurityException("Folder permission was revoked")
            VaultStats(1, 1, 0, 0)
        }
        try {
            controller.ensureIndexed("folder")
            val failed = withTimeout(5_000) { controller.state.first { !it.running && it.message.startsWith("Indexing failed:") } }
            assertFalse(failed.ready)
            assertEquals("folder", failed.selectionId)
            controller.ensureIndexed("folder")
            assertEquals(1, calls.get())
            controller.refresh("folder")
            assertTrue(withTimeout(5_000) { controller.state.first { it.ready } }.ready)
        } finally {
            lifetime.cancelAndJoin()
        }
    }
}
