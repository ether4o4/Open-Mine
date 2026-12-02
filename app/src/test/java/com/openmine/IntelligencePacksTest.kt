package com.openmine

import org.junit.Assert.*
import org.junit.Test

class IntelligencePacksTest {
    @Test fun routesIndependentAndCombinedExpertise() {
        assertEquals(listOf("software-engineering"), IntelligencePacks.select("Fix this Kotlin bug"))
        assertEquals(listOf("music-creation"), IntelligencePacks.select("Write lyrics and a vocal chain"))
        assertEquals(listOf("software-engineering", "music-creation"), IntelligencePacks.select("Write a Python script for vocal stems"))
        assertTrue(IntelligencePacks.select("What is the capital of Canada?").isEmpty())
        assertTrue(IntelligencePacks.select("Wrap this present").isEmpty())
    }

    @Test fun explicitContinuationRetainsOnlyLatestRelevantTopic() {
        val history = listOf("Fix Kotlin code" to "Done", "Write a song" to "Draft")
        assertEquals(listOf("music-creation"), IntelligencePacks.select("Make it shorter", history))
        assertEquals(listOf("software-engineering"), IntelligencePacks.select("Debug this Python code", history))
        assertTrue(IntelligencePacks.select("What time is it?", history).isEmpty())
    }

    @Test fun coreAlwaysLoadsAndUnselectedPacksDoNot() {
        val paths = mutableListOf<String>()
        val prompt = IntelligencePacks.prompt("Write lyrics") { paths.add(it); "fixture: $it" }
        assertEquals(4, paths.size)
        assertTrue(prompt.contains("OPEN MINE CORE"))
        assertTrue(prompt.contains("core/INTRODUCTION.md"))
        assertTrue(prompt.contains("core/BEHAVIOR.md"))
        assertTrue(prompt.contains("core/FOUNDATIONS.md"))
        assertTrue(prompt.contains("music-creation/SKILL.md"))
        assertFalse(prompt.contains("software-engineering/SKILL.md"))
        assertFalse(prompt.contains("WELCOME.txt"))
    }

    @Test fun oversizedAndMissingGuidanceFailsRatherThanSilentlyTruncating() {
        assertTrue(runCatching { IntelligencePacks.prompt("Hello") { "" } }.isFailure)
        assertTrue(runCatching { IntelligencePacks.prompt("Hello") { "x".repeat(4201) } }.isFailure)
        assertTrue(runCatching { IntelligencePacks.prompt("Python lyrics") { "x".repeat(3000) } }.isFailure)
    }
}
