package com.openmine

import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test

class IntelligenceAssetsTest {
    @Test fun packagedCoreAndBothPacksAreReadableWithinBudget() {
        val assets = InstrumentationRegistry.getInstrumentation().targetContext.assets
        fun load(path: String) = assets.open(path).bufferedReader(Charsets.UTF_8).use { it.readText() }
        val prompt = IntelligencePacks.prompt("Write a Python script for vocal stems", load = ::load)
        assertTrue(prompt.contains("# Identity"))
        assertTrue(prompt.contains("# Operating standard"))
        assertTrue(prompt.contains("# General knowledge and verification"))
        assertTrue(prompt.contains("# Software engineering"))
        assertTrue(prompt.contains("# Music creation"))
        assertTrue(prompt.length <= 9500)
        assertTrue(load(IntelligencePacks.WELCOME).startsWith("Welcome to Open Mine."))
        val general = IntelligencePacks.prompt("Hello", load = ::load)
        assertFalse(general.contains("# Software engineering"))
        assertFalse(general.contains("# Music creation"))
    }
}
