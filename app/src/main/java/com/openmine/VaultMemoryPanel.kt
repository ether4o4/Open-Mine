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
import kotlinx.coroutines.*

@Composable
fun VaultMemoryPanel() {
    val context = LocalContext.current.applicationContext
    val scope = rememberCoroutineScope()
    var selected by remember { mutableStateOf(VaultAccess.current(context)) }
    var busy by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf("") }
    var query by remember { mutableStateOf("") }
    var results by remember { mutableStateOf<List<VaultHit>>(emptyList()) }
    var page by remember { mutableStateOf("") }
    var pagePath by remember { mutableStateOf<String?>(null) }
    var offset by remember { mutableStateOf(0) }
    var disconnect by remember { mutableStateOf(false) }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
        if (uri != null) scope.launch {
            busy = true
            try {
                selected = withContext(Dispatchers.IO) { VaultAccess.select(context, uri) }
                results = emptyList()
                status = "Folder connected. Refresh to index it; enable vault access in Assistant sources to use it in chat."
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) { status = e.message ?: "Could not select folder" }
            finally { busy = false }
        }
    }
    fun openPage(path: String, start: Int) {
        val id = selected?.id ?: return
        scope.launch {
            busy = true
            try {
                page = runInterruptible(Dispatchers.IO) { VaultAccess.read(context, id, path, start) }
                offset = start
                pagePath = path
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) { status = e.message ?: "Could not read note" }
            finally { busy = false }
        }
    }
    HorizontalDivider(Modifier.padding(vertical = 8.dp))
    Text("Obsidian vault", style = MaterialTheme.typography.titleMedium)
    Text("Choose your existing Obsidian folder. Notes, code, Canvas and supported documents are indexed locally. Other formats are searchable by filename. Originals stay unchanged.")
    Text(selected?.label ?: "No vault connected")
    TextButton({ picker.launch(selected?.uri) }, enabled = !busy) { Text("Choose Obsidian folder") }
    if (selected != null) {
        Row {
            TextButton({
                val id = selected?.id ?: return@TextButton
                scope.launch {
                    busy = true
                    status = "Indexing selected folder..."
                    try {
                        val stats = runInterruptible(Dispatchers.IO) { VaultAccess.refresh(context, id) }
                        status = stats.toString()
                    } catch (e: CancellationException) { throw e }
                    catch (e: Exception) { status = e.message ?: "Indexing failed" }
                    finally { busy = false }
                }
            }, enabled = !busy) { Text("Refresh index") }
            TextButton({ disconnect = true }, enabled = !busy) { Text("Disconnect") }
        }
        OutlinedTextField(query, { query = it }, label = { Text("Search vault") },
            singleLine = true, modifier = Modifier.fillMaxWidth())
        TextButton({
            val id = selected?.id ?: return@TextButton
            scope.launch {
                busy = true
                try {
                    results = runInterruptible(Dispatchers.IO) { VaultAccess.search(context, id, query) }
                    status = results.size.toString() + " matching files"
                } catch (e: CancellationException) { throw e }
                catch (e: Exception) { status = e.message ?: "Search failed" }
                finally { busy = false }
            }
        }, enabled = !busy && query.isNotBlank()) { Text("Search") }
        for (hit in results) {
            TextButton({ openPage(hit.path, hit.offset) }, enabled = !busy) { Text(hit.path) }
            Text(hit.status + " · offset " + hit.offset, style = MaterialTheme.typography.bodySmall)
        }
    }
    if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
    if (status.isNotBlank()) Text(status)
    if (disconnect) AlertDialog(onDismissRequest = { disconnect = false }, title = { Text("Disconnect vault?") },
        text = { Text("Remove the local search index and this vault connection. Your Obsidian files remain unchanged. Previously sent excerpts may remain in conversation history.") },
        confirmButton = { TextButton({
            disconnect = false
            scope.launch {
                busy = true
                try {
                    withContext(Dispatchers.IO) { VaultAccess.clear(context) }
                    selected = null; results = emptyList(); status = "Vault disconnected"
                } catch (e: CancellationException) { throw e }
                catch (e: Exception) { status = e.message ?: "Disconnect failed" }
                finally { busy = false }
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
