package com.openmine

import com.openmine.vault.VaultText
import com.openmine.vault.VaultTools
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class VaultScopeTest {
    @Test fun scopeRoundTrip() {
        val a=AssistantConversation(vaultSelectionId="root-1")
        val s=AssistantSession(conversations=listOf(a))
        assertEquals("root-1",AssistantSessionStore.decode(AssistantSessionStore.encode(s)).retrievalScope().vaultSelectionId)
        assertNull(AssistantSession().retrievalScope().vaultSelectionId)
    }
    @Test fun rejectsOutsidePathsAndInvalidArguments() {
        assertFalse(VaultText.validPath("../private.md"))
        assertFalse(VaultText.validPath("/private.md"))
        assertTrue(VaultText.validPath("Music/README.md"))
        assertTrue(runCatching { VaultTools.validate("read_vault",JSONObject().put("path","../private.md").put("offset",0)) }.isFailure)
        assertTrue(runCatching { VaultTools.validate("read_vault",JSONObject().put("path","Music/README.md").put("offset",-1)) }.isFailure)
        assertTrue(runCatching { VaultTools.validate("search_vault",JSONObject().put("query","music").put("extra",true)) }.isFailure)
    }
}
