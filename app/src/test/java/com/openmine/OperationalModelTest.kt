package com.openmine

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class OperationalModelTest {
    private fun scope(vault:String?=null)=RetrievalScope("test",vaultSelectionId=vault)
    @Test fun fastPathIsNarrowAndPermissionAware(){
        assertEquals("search_library",OperationalModel.directIntent("search library for vocals",scope())?.name)
        assertNull(OperationalModel.directIntent("search vault for vocals",scope()))
        assertEquals("search_vault",OperationalModel.directIntent("search vault for vocals",scope("root"))?.name)
        assertNull(OperationalModel.directIntent("search my emails",scope()))
        assertNull(OperationalModel.directIntent("Explain how to search library for vocals",scope()))
    }
    @Test fun delegationRequiresExactEnvelope(){
        val valid=JSONObject().put("open_mine_tool_request",JSONObject().put("task","search library for vocals")).toString()
        assertEquals("search library for vocals",OperationalModel.delegatedTask(valid))
        assertNull(OperationalModel.delegatedTask("Example: "+valid))
        assertNull(OperationalModel.delegatedTask(JSONObject(valid).put("extra",true).toString()))
    }
    @Test fun rejectsUnsupportedOrMismatchedProposals(){
        val call=JSONObject().put("id","1").put("function",JSONObject().put("name","search_library")
            .put("arguments",JSONObject().put("query","vocals").toString()))
        val response=JSONObject().put("choices",JSONArray().put(JSONObject().put("finish_reason","tool_calls")
            .put("message",JSONObject().put("tool_calls",JSONArray().put(call)))))
        val proposal=OperationalModel.parseProposal(response,AssistantTools.definitions(scope()))!!
        assertTrue(OperationalModel.matches(OperationalModel.DirectIntent("search_library","vocals"),proposal))
        assertFalse(OperationalModel.matches(OperationalModel.DirectIntent("search_library","other"),proposal))
        assertNull(OperationalModel.parseProposal(response,emptyList()))
        response.getJSONArray("choices").getJSONObject(0).put("finish_reason","length")
        assertNull(OperationalModel.parseProposal(response,AssistantTools.definitions(scope())))
    }
    @Test fun registryNeverAdvertisesUnapprovedVaultOrProject(){
        val names=AssistantTools.definitions(scope()).map(AssistantTools::name)
        assertEquals(setOf("search_library","linux_system_info"),names.toSet())
    }
}
