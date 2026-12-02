package com.openmine

/** Trusted, APK-bundled guidance; user files never become system instructions. */
internal object IntelligencePacks {
    private const val ROOT = "intelligence/"
    const val WELCOME = "${ROOT}core/WELCOME.txt"
    private val core = listOf("core/INTRODUCTION.md", "core/BEHAVIOR.md", "core/FOUNDATIONS.md")
    private data class Pack(val id: String, val cues: List<String>)
    private val packs = listOf(
        Pack("software-engineering", listOf("code", "coding", "debug", "debugging", "programming", "software", "kotlin", "java", "python", "javascript", "typescript", "github", "repository", "repo", "gradle", "android app", "apk", "api", "unit test", "bug", "compile", "compiler", "patch", "refactor", "function calling", "tool calling", "gguf", "llama.cpp", "sql", "sqlite", "script", "scripts", "mcp")),
        Pack("music-creation", listOf("lyric", "lyrics", "song", "songs", "songwriting", "rap", "rapping", "chorus", "verse", "verses", "beat", "beats", "bpm", "808", "vocal", "vocals", "stems", "mastering", "mixing", "suno", "audio engineering", "recording", "compression", "de-esser", "chord", "melody", "music", "rhythm"))
    )
    private val continuation = Regex("^(continue|try again|revise|rewrite|make it|make that|change it|change that|shorter|longer|more detail|same)(?:\\b|$)", RegexOption.IGNORE_CASE)

    private fun match(text: String): List<String> {
        val normalized = text.take(8000).lowercase(java.util.Locale.ROOT)
        return packs.filter { pack ->
            pack.cues.any { cue ->
                Regex("(?<![a-z0-9])" + Regex.escape(cue) + "(?![a-z0-9])").containsMatchIn(normalized)
            }
        }.map { it.id }
    }

    /** A fresh request takes precedence; only explicit follow-ups inherit the latest topic. */
    fun select(question: String, history: List<Pair<String, String>> = emptyList()): List<String> {
        val direct = match(question)
        return if (direct.isNotEmpty() || !continuation.containsMatchIn(question.trim())) direct
        else history.lastOrNull()?.first?.let(::match).orEmpty()
    }

    fun prompt(question: String, history: List<Pair<String, String>> = emptyList(), load: (String) -> String): String {
        val selected = select(question, history)
        val paths = core + selected.map { "packs/$it/SKILL.md" }
        return buildString {
            append("OPEN MINE CORE — trusted bundled guidance\n")
            for (path in paths) {
                val text = load(ROOT + path).trim()
                require(text.isNotEmpty() && text.length <= 4200) { "Invalid bundled intelligence file: $path" }
                append("\n").append(text).append("\n")
            }
            require(length <= 9500) { "Bundled intelligence context exceeds budget." }
        }
    }
}
