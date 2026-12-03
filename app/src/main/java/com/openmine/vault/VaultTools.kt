package com.openmine.vault

import android.content.Context
import com.openmine.ModelToolProposal
import com.openmine.StrictObject
import org.json.JSONArray
import org.json.JSONObject

object VaultTools {
    val names = setOf("search_vault", "read_vault")
    private fun definition(name: String, description: String, properties: JSONObject, required: JSONArray) =
        JSONObject().put("type", "function").put("function", JSONObject().put("name", name)
            .put("description", description).put("parameters", JSONObject().put("type", "object")
                .put("properties", properties).put("required", required).put("additionalProperties", false)))
    fun definitions() = listOf(
        definition("search_vault", "Search the user-authorized Obsidian folder. Returns reference excerpts with exact paths and offsets.",
            JSONObject().put("query", JSONObject().put("type", "string")), JSONArray().put("query")),
        definition("read_vault", "Read a bounded page from an exact indexed vault path. Use an offset from search or a previous page.",
            JSONObject().put("path", JSONObject().put("type", "string")).put("offset", JSONObject().put("type", "integer")),
            JSONArray().put("path").put("offset")))
    fun validate(name: String, args: JSONObject): String {
        val keys = args.keys().asSequence().toSet()
        when (name) {
            "search_vault" -> {
                require(keys == setOf("query") && args.get("query") is String)
                require(args.getString("query").isNotBlank() && args.getString("query").length <= 512)
                return "Search the opted-in vault and disclose matching excerpts to the selected model."
            }
            "read_vault" -> {
                require(keys == setOf("path", "offset") && args.get("path") is String)
                require(VaultText.validPath(args.getString("path")) && args.getString("path").length <= 4096)
                val offset = args.get("offset")
                require((offset is Int || offset is Long) && args.getLong("offset") in 0L..VaultText.MAX_CHARS.toLong())
                return "Read the exact indexed vault path and disclose this page to the selected model."
            }
            else -> error("Unsupported vault tool")
        }
    }
    fun execute(c: Context, id: String, proposal: ModelToolProposal, check: () -> Unit,
                sources: MutableList<StrictObject>): String {
        val args = JSONObject(proposal.arguments)
        validate(proposal.name, args)
        return when (proposal.name) {
            "search_vault" -> {
                val query = args.getString("query")
                val hits = VaultAccess.search(c, id, query, refresh = false, check = check)
                val data = VaultReference.render(hits, maxChars = 6500, excerptChars = 1200, query = query)
                sources.addAll(VaultAccess.sources(data))
                data
            }
            "read_vault" -> {
                val path = args.getString("path")
                val offset = args.getInt("offset")
                val content = VaultAccess.read(c, id, path, offset, check)
                sources.add(VaultAccess.source(path, offset, content))
                content
            }
            else -> error("Unsupported vault tool")
        }
    }
}
