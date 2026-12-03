package com.openmine.vault

import android.content.Context
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/** A local indexing task belongs to the application, not to an individual screen. */
class VaultIndexController internal constructor(
    private val scope: CoroutineScope,
    private val indexer: (String, (Int, Int) -> Unit, () -> Unit) -> VaultStats,
) {
    data class State(
        val selectionId: String? = null,
        val running: Boolean = false,
        val ready: Boolean = false,
        val processed: Int = 0,
        val total: Int? = null,
        val message: String = "",
    )

    private val mutableState = MutableStateFlow(State())
    val state: StateFlow<State> = mutableState.asStateFlow()
    private var job: Job? = null
    private var request = 0L

    /** Restores old saved selections too; reopening the panel never duplicates active work. */
    @Synchronized fun ensureIndexed(selectionId: String) {
        if (mutableState.value.selectionId != selectionId) start(selectionId)
    }

    @Synchronized fun refresh(selectionId: String) = start(selectionId)

    @Synchronized private fun start(selectionId: String) {
        val previous = job
        val token = ++request
        previous?.cancel()
        mutableState.value = State(selectionId, running = true, message = "Scanning selected folder...")
        job = scope.launch {
            try {
                previous?.join()
                ensureActive()
                val activeJob = coroutineContext.job
                val stats = runInterruptible(Dispatchers.IO) {
                    indexer(selectionId, { done, total ->
                        publish(token) { it.copy(processed = done, total = total,
                            message = "Indexing $done of $total files...") }
                    }, { activeJob.ensureActive() })
                }
                ensureActive()
                publish(token) { State(selectionId, ready = true, processed = stats.files,
                    total = stats.files, message = "Index ready. $stats") }
            } catch (cancelled: CancellationException) {
                publish(token) { it.copy(running = false, ready = false,
                    message = "Indexing stopped. Refresh index to continue.") }
                throw cancelled
            } catch (failure: Exception) {
                publish(token) { it.copy(running = false, ready = false,
                    message = "Indexing failed: ${failure.message ?: "Could not read the selected folder"}") }
            }
        }
    }

    @Synchronized private fun publish(token: Long, update: (State) -> State) {
        if (request == token) mutableState.value = update(mutableState.value)
    }

    @Synchronized fun stop() {
        if (!mutableState.value.running) return
        ++request
        job?.cancel()
        mutableState.value = mutableState.value.copy(running = false, ready = false,
            message = "Indexing stopped. Refresh index to continue.")
    }

    @Synchronized fun unavailable(selectionId: String) {
        if (mutableState.value.selectionId != selectionId) return
        ++request
        job?.cancel()
        mutableState.value = mutableState.value.copy(running = false, ready = false,
            message = "Folder index unavailable. Refresh index or choose the folder again.")
    }

    @Synchronized fun disconnected() {
        ++request
        job?.cancel()
        mutableState.value = State()
    }

    companion object {
        @Volatile private var instance: VaultIndexController? = null
        fun get(context: Context): VaultIndexController = instance ?: synchronized(this) {
            instance ?: run {
                val app = context.applicationContext
                VaultIndexController(CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)) { id, progress, check ->
                    VaultAccess.refresh(app, id, progress, check)
                }.also { instance = it }
            }
        }
    }
}
