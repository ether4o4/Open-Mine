package com.openmine

import android.content.Context
import com.openmine.vault.VaultAccess
import com.openmine.vault.VaultTools
import org.json.JSONArray
import org.json.JSONObject

/** Shared capability registry and approval gate; models propose, application code executes. */
object AssistantTools {
    fun definitions(scope: RetrievalScope): List<JSONObject> {
        fun tool(name: String, description: String, properties: JSONObject, required: JSONArray) =
            JSONObject().put("type","function").put("function",JSONObject().put("name",name)
                .put("description",description).put("parameters",JSONObject().put("type","object")
                    .put("properties",properties).put("required",required).put("additionalProperties",false)))
        return buildList {
            add(tool("search_library","Read matching authorized local library records.",
                JSONObject().put("query",JSONObject().put("type","string")),JSONArray().put("query")))
            add(tool("linux_system_info","Read fixed uname system information. No command arguments.",
                JSONObject(),JSONArray()))
            if(scope.projectId!=null)addAll(ProjectModelTools.definitions())
            if(scope.vaultSelectionId!=null)addAll(VaultTools.definitions())
        }
    }
    fun name(definition: JSONObject): String = definition.getJSONObject("function").getString("name")
    fun permitted(scope: RetrievalScope, name: String): Boolean = definitions(scope).any { name(it)==name }

    fun execute(c: Context, scope: RetrievalScope, raw: ModelToolProposal, control: ModelRequestControl,
                review: (ModelToolProposal)->Boolean, progress: (String)->Unit, audit: (String)->Unit,
                sources: MutableList<StrictObject>, localOnly: Boolean=false): String {
        control.checkActive()
        require(permitted(scope,raw.name)) { "Tool is not authorized for this conversation; no action ran." }
        RetrievalPolicy.requireActiveProject(OpenMineObjectStore.all(c),scope)
        if(raw.name in VaultTools.names)VaultAccess.requireSelection(c,requireNotNull(scope.vaultSelectionId))
        var proposal=raw
        if(raw.name in ProjectModelTools.names)proposal=proposal.copy(effect=proposal.effect+"\nProject: "+scope.projectId)
        if(localOnly)proposal=proposal.copy(effect=proposal.effect
            .replace("to the selected model server","locally on this device")
            .replace("to the selected model","locally on this device")+
            "\nThis direct result is shown locally and is not sent to the primary model.")
        progress("Awaiting your review: "+proposal.name)
        var approved=false
        val result=ReviewedModelTools.execute(proposal,{request->
            val decision=review(request)
            control.checkActive()
            approved=decision
            decision
        }){
            control.checkActive()
            progress("Running approved "+proposal.name)
            try {
                when(proposal.name){
                    in VaultTools.names -> {
                        val id=requireNotNull(scope.vaultSelectionId)
                        if(localOnly)VaultAccess.refresh(c,id,check={control.checkActive()})
                        VaultTools.execute(c,id,proposal,{control.checkActive()},sources)
                    }
                    "search_library" -> {
                        RetrievalPolicy.requireActiveProject(OpenMineObjectStore.all(c),scope)
                        val query=JSONObject(proposal.arguments).getString("query")
                        val matches=RetrievalPolicy.filter(OpenMineObjectStore.search(c,query),scope).take(5)
                        sources.addAll(matches)
                        matches.joinToString("\n"){it.raw}.take(10000).ifBlank{"No matching sources."}
                    }
                    "linux_system_info" -> com.openmine.sandbox.OpenMineRuntime.get(c).systemInfo { control.checkActive() }
                    in ProjectModelTools.names ->
                        ProjectModelTools.execute(c.filesDir,OpenMineObjectStore.all(c),scope,proposal){control.checkActive()}
                    else -> error("Unsupported capability; no tool ran.")
                }
            }catch(e:ModelRequestCancelledException){throw e}
            catch(e:Exception){
                control.checkActive()
                JSONObject().put("error",e.message ?: "Tool failed").put("succeeded",false).toString()
            }
        }
        control.checkActive()
        audit((if(approved)"Approved " else "Declined ")+proposal.name+" "+proposal.arguments+"\n"+result.take(1200))
        return result
    }
}
