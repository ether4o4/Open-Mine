package com.openmine

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.openmine.vault.VaultAccess
import com.openmine.vault.VaultHit
import com.openmine.vault.VaultIndexController
import kotlinx.coroutines.*

@Composable
fun VaultMemoryPanel() {
    val context = LocalContext.current.applicationContext
    val scope = rememberCoroutineScope()
    val indexer = remember { VaultIndexController.get(context) }
    val index = indexer.state.collectAsState().value
    var selected by remember { mutableStateOf(VaultAccess.current(context)) }
    var working by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf("") }
    var query by remember { mutableStateOf("") }
    var results by remember { mutableStateOf<List<VaultHit>>(emptyList()) }
    var page by remember { mutableStateOf("") }
    var pagePath by remember { mutableStateOf<String?>(null) }
    var offset by remember { mutableStateOf(0) }
    var disconnect by remember { mutableStateOf(false) }
    val matchingIndex = selected != null && index.selectionId == selected?.id
    val indexing = matchingIndex && index.running
    val ready = matchingIndex && index.ready
    val busy = working || indexing

    // Saved selections from earlier versions are indexed on first opening too.
    // The controller continues running when this panel leaves composition.
    LaunchedEffect(selected?.id) {
        selected?.let {
            val permitted = withContext(Dispatchers.IO) { VaultAccess.hasReadGrant(context, it) }
            if (permitted) indexer.ensureIndexed(it.id) else indexer.refresh(it.id)
        }
    }

    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
        if (uri != null) scope.launch {
            working = true
            try {
                val next = withContext(Dispatchers.IO) {
                    // Queue application-owned work before the cancellable return to this screen.
                    VaultAccess.select(context, uri).also { indexer.refresh(it.id) }
                }
                selected = next
                results = emptyList(); pagePath = null; page = ""; query = ""; status = ""
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) { status = e.message ?: "Could not select folder" }
            finally { working = false }
        }
    }
    fun openPage(path: String, start: Int) {
        val id = selected?.id ?: return
        scope.launch {
            working = true
            try {
                val activeJob = coroutineContext.job
                page = runInterruptible(Dispatchers.IO) {
                    VaultAccess.read(context, id, path, start, check = { activeJob.ensureActive() })
                }
                offset = start
                pagePath = path
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) {
                status = e.message ?: "Could not read document"
                indexer.unavailable(id)
            }
            finally { working = false }
        }
    }
    HorizontalDivider(Modifier.padding(vertical = 8.dp))
    Text("Knowledge folder", style = MaterialTheme.typography.titleMedium)
    Text("Choose a folder or an Obsidian vault. Open Mine builds its knowledge index automatically, including subfolders. Notes, code, Canvas and supported documents have searchable text; other formats are searchable by filename.")
    Text(selected?.label ?: "No knowledge folder connected")
    TextButton({ picker.launch(selected?.uri) }, enabled = !busy) { Text("Choose knowledge folder") }
    if (selected != null) {
        Text("Folder access and indexing stay on this device. In Assistant sources, choose whether this conversation may send matching excerpts to its selected model. Your original files stay unchanged.")
        Row {
            TextButton({
                selected?.let { status = ""; results = emptyList(); indexer.refresh(it.id) }
            }, enabled = !busy) { Text("Refresh index") }
            if (indexing) TextButton({ indexer.stop() }) { Text("Stop indexing") }
            TextButton({ disconnect = true }, enabled = !busy) { Text("Disconnect") }
        }
        OutlinedTextField(query, { query = it }, label = { Text("Search knowledge folder") },
            singleLine = true, modifier = Modifier.fillMaxWidth())
        TextButton({
            val id = selected?.id ?: return@TextButton
            scope.launch {
                working = true
                try {
                    val activeJob = coroutineContext.job
                    results = runInterruptible(Dispatchers.IO) {
                        VaultAccess.search(context, id, query, refresh = false, check = { activeJob.ensureActive() })
                    }
                    status = results.size.toString() + " matching files"
                } catch (e: CancellationException) { throw e }
                catch (e: Exception) {
                    status = e.message ?: "Search failed"
                    indexer.unavailable(id)
                }
                finally { working = false }
            }
        }, enabled = !busy && ready && query.isNotBlank()) { Text("Search") }
        for (hit in results) {
            TextButton({ openPage(hit.path, hit.offset) }, enabled = !busy) { Text(hit.path) }
            Text(hit.status + " · offset " + hit.offset, style = MaterialTheme.typography.bodySmall)
        }
    }
    val total = index.total ?: 0
    if (indexing && total > 0) {
        val fraction = (index.processed.toFloat() / total).coerceIn(0f, 1f)
        LinearProgressIndicator(progress = { fraction }, modifier = Modifier.fillMaxWidth())
    } else if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
    if (matchingIndex && index.message.isNotBlank()) Text(index.message)
    if (status.isNotBlank()) Text(status)
    if (disconnect) AlertDialog(onDismissRequest = { disconnect = false }, title = { Text("Disconnect knowledge folder?") },
        text = { Text("Remove the local search index and this folder connection. Your files remain unchanged. Previously sent excerpts may remain in conversation history.") },
        confirmButton = { TextButton({
            disconnect = false
            scope.launch {
                working = true
                try {
                    withContext(Dispatchers.IO) { VaultAccess.clear(context) }
                    indexer.disconnected()
                    selected = null; results = emptyList(); pagePath = null; page = ""; status = "Knowledge folder disconnected"
                } catch (e: CancellationException) { throw e }
                catch (e: Exception) { status = e.message ?: "Disconnect failed" }
                finally { working = false }
            }
        }) { Text("Disconnect") } }, dismissButton = { TextButton({ disconnect = false }) { Text("Keep") } })
    pagePath?.let { path ->
        val next = Regex("""\[More text: read_vault at offset (\d+)]""").findAll(page).lastOrNull()?.groupValues?.get(1)?.toIntOrNull()
        AlertDialog(onDismissRequest = { pagePath = null }, title = { Text(path) },
            text = { SelectionContainer { Column(Modifier.verticalScroll(rememberScrollState())) { Text(page) } } },
            confirmButton = { Row {
                if (offset > 0) TextButton({ openPage(path, 0) }, enabled = !busy) { Text("Start") }
                if (next != null) TextButton({ openPage(path, next) }, enabled = !busy) { Text("Next") }
                TextButton({ pagePath = null }) { Text("Close") }
            } })
    }
    HorizontalDivider(Modifier.padding(vertical = 8.dp))
}
