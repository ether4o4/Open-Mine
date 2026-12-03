package com.openmine.vault

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.DocumentsContract
import com.openmine.StrictObject
import org.json.JSONArray
import java.util.UUID

/** User-selected SAF root; local, disposable index. No access outside that root. */
object VaultAccess {
    data class Selection(val id: String, val uri: Uri, val ownedGrant: Boolean) {
        val label: String get() = runCatching { DocumentsContract.getTreeDocumentId(uri) }.getOrDefault("Selected folder")
    }
    private val lock = Any()
    private fun prefs(c: Context) = c.getSharedPreferences("obsidian_vault", Context.MODE_PRIVATE)
    fun current(c: Context): Selection? {
        val pref = prefs(c)
        val id = pref.getString("selection_id", null) ?: return null
        val uri = pref.getString("tree_uri", null) ?: return null
        return Selection(id, Uri.parse(uri), pref.getBoolean("owned_grant", false))
    }
    fun hasReadGrant(c: Context, s: Selection): Boolean =
        c.contentResolver.persistedUriPermissions.any { it.uri == s.uri && it.isReadPermission }

    fun requireSelection(c: Context, id: String): Selection {
        val s = current(c)
        require(s != null && s.id == id && hasReadGrant(c, s)) {
            "Knowledge folder changed or permission was revoked. Select the folder and enable it in this conversation's sources again."
        }
        return s
    }
    fun select(c: Context, uri: Uri): Selection = synchronized(lock) {
        require(DocumentsContract.isTreeUri(uri)) { "Select a folder, not an individual file." }
        val old = current(c)
        if (old != null && old.uri == uri && hasReadGrant(c, old)) return@synchronized old
        val already = c.contentResolver.persistedUriPermissions.any { it.uri == uri && it.isReadPermission }
        if (!already) c.contentResolver.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
        val next = Selection(UUID.randomUUID().toString(), uri, !already)
        try {
            require(hasReadGrant(c, next)) { "Android did not retain read permission." }
            check(prefs(c).edit().putString("selection_id", next.id).putString("tree_uri", uri.toString())
                .putBoolean("owned_grant", next.ownedGrant).commit()) { "Could not save vault selection." }
        } catch (e: Exception) {
            release(c, next)
            throw e
        }
        c.deleteDatabase("vault-reference.db")
        if (old != null && old.uri != uri) release(c, old)
        next
    }
    private fun release(c: Context, s: Selection) {
        if (s.ownedGrant) runCatching {
            c.contentResolver.releasePersistableUriPermission(s.uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
    }
    fun clear(c: Context) = synchronized(lock) {
        val old = current(c)
        check(prefs(c).edit().clear().commit()) { "Could not disconnect vault." }
        c.deleteDatabase("vault-reference.db")
        old?.let { release(c, it) }
        Unit
    }
    private fun <T> withIndex(c: Context, id: String, check: () -> Unit, refresh: Boolean,
                              progress: (Int, Int) -> Unit = { _, _ -> }, block: (VaultIndex) -> T): T =
        synchronized(lock) {
            check()
            val s = requireSelection(c, id)
            VaultIndex(c).use { index ->
                if (refresh) {
                    val docs = VaultDocuments(c.contentResolver, s.uri, check)
                    val files = docs.list()
                    val extractor = VaultExtractor(c, docs, check)
                    index.refresh(s.id, files, progress = progress, check = check) { extractor.extract(it) }
                }
                index.requireTree(s.id)
                check()
                val result = block(index)
                requireSelection(c, id)
                check()
                result
            }
        }
    fun refresh(c: Context, id: String, progress: (Int, Int) -> Unit = { _, _ -> }, check: () -> Unit = {}): VaultStats =
        withIndex(c, id, check, true, progress) { it.stats() }
    fun search(c: Context, id: String, query: String, refresh: Boolean = true, check: () -> Unit = {}): List<VaultHit> =
        withIndex(c, id, check, refresh) { it.search(query, 12, distinctFiles = true) }
    fun read(c: Context, id: String, path: String, offset: Int = 0, check: () -> Unit = {}): String =
        withIndex(c, id, check, false) { it.read(path, offset) }
    fun reference(c: Context, id: String, query: String, check: () -> Unit): String =
        withIndex(c, id, check, true) { index ->
            val hits = listOfNotNull(index.coreIndex()) + index.search(query, 5, distinctFiles = true)
            VaultReference.render(hits, maxChars = VaultReference.CONTEXT_CHARS, excerptChars = 1100,
                coreExcerptChars = 1600, query = query)
        }

    fun sources(json: String): List<StrictObject> {
        val rows = JSONArray(json)
        return (0 until rows.length()).map { i ->
            val row = rows.getJSONObject(i)
            source(row.getString("path"), row.getInt("offset"), row.toString())
        }
    }
    fun source(path: String, offset: Int, content: String) = StrictObject(
        mapOf("OBJECT_ID" to ("vault:" + path + "@" + offset), "OBJECT_TITLE" to path,
            "OBJECT_TYPE" to "KNOWLEDGE", "OBJECT_STATUS" to "DRAFT"),
        emptyMap(), content)
}
