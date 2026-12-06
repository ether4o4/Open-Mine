package com.openmine

import org.yaml.snakeyaml.Yaml
import org.yaml.snakeyaml.LoaderOptions
import org.yaml.snakeyaml.constructor.SafeConstructor
import java.security.MessageDigest
import java.util.Locale

/** Local Markdown exchange. YAML is data, never executable object construction. */
object ObsidianMarkdown {
    private fun yaml()=Yaml(SafeConstructor(LoaderOptions().apply {
        isAllowDuplicateKeys=false; maxAliasesForCollections=0; nestingDepthLimit=20
        codePointLimit=OpenMineObjectFormat.MAX_RECORD_BYTES
    }))
    private fun properties(source:String):Map<String,Any?> {
        require(yaml().parse(java.io.StringReader(source)).none{it is org.yaml.snakeyaml.events.AliasEvent}){"YAML aliases are unsupported; expand properties before importing"}
        val loaded=yaml().load<Any?>(source) ?: return emptyMap()
        require(loaded is Map<*,*> && loaded.keys.all{it is String}){"Note properties must be a YAML mapping with text keys"}
        @Suppress("UNCHECKED_CAST") return loaded as Map<String,Any?>
    }
    private fun list(value:Any?):String=when(value){
        null->"NONE"
        is List<*>->value.joinToString(", "){require(it is String){"Tags and aliases must contain text"};it}.ifBlank{"NONE"}
        is String->value.ifBlank{"NONE"}
        else->error("Tags and aliases must be text or lists")
    }
    fun importNote(input:String,filename:String):StrictObject {
        require(input.toByteArray(Charsets.UTF_8).size<=OpenMineObjectFormat.MAX_RECORD_BYTES){"Markdown exceeds 1 MiB"}
        val source=input.removePrefix("\uFEFF").replace("\r\n","\n")
        require('\r' !in source && '\u0000' !in source){"Markdown contains unsupported control characters"}
        var body=source;var props=emptyMap<String,Any?>()
        if(source.startsWith("---\n")){
            val end=Regex("(?m)^---[ \t]*$").find(source,4) ?: error("Unclosed YAML properties; add a closing --- line")
            props=properties(source.substring(4,end.range.first));body=source.substring(end.range.last+1).removePrefix("\n")
        }
        require(body.isNotBlank()){"Markdown note has no body text"}
        require(!props.containsKey("title") || props["title"] is String){"title must be text"}
        val title=(props["title"] as? String)?.takeIf{it.isNotBlank()} ?: filename.substringBeforeLast('.').ifBlank{"Untitled note"}
        val seed=OpenMineObjectFormat.template("KNOWLEDGE",title,"Imported Markdown note","NONE",filename,"Reference note","See MARKDOWN_BODY","NONE","NONE","NONE","NONE","NONE","NONE","NONE","NONE","NONE","NONE","NONE","NONE","NONE","NONE","DRAFT","NONE","NONE")
        val sections=seed.sections.mapValues{it.value.toMutableMap()}.toMutableMap()
        val owned=props["openmine_format"]?.toString()
        if(owned!=null){
            require(owned=="1"){"Unsupported Open Mine Markdown version"}
            require(props["openmine_object_id"] is String){"Missing openmine_object_id; restore it to preserve this note identity"}
            sections.values.forEach{fields->fields.keys.toList().forEach{label->
                val key="openmine_"+label.lowercase(Locale.ROOT)
                if(props.containsKey(key)){
                    val value=props[key];require(value is String || value is Number || value is Boolean){"$key must be a scalar property"}
                    fields[label]=value.toString()
                }
            }}
        }else{
            sections.getValue("OPEN_MINE_OBJECT")["OBJECT_ID"]="knowledge.obsidian."+MessageDigest.getInstance("SHA-256").digest(filename.toByteArray()).take(12).joinToString(""){"%02x".format(it)}
        }
        sections.getValue("OPEN_MINE_OBJECT")["OBJECT_TITLE"]=title
        if(props.containsKey("tags"))sections.getValue("OPEN_MINE_OBJECT")["OBJECT_TAGS"]=list(props["tags"])
        if(props.containsKey("aliases"))sections.getValue("CONTEXT_INDEX")["INDEX_ALIASES"]=list(props["aliases"])
        sections["MARKDOWN"]=linkedMapOf("MARKDOWN_BODY" to body,"MARKDOWN_PROPERTIES" to yaml().dump(props).trimEnd(),"MARKDOWN_FILENAME" to safeFilename(filename))
        val raw=OpenMineObjectFormat.serialize(seed.copy(sections=sections))
        val checked=OpenMineObjectFormat.validate(raw)
        require(checked.valid){checked.errors.joinToString("\n")}
        return checked.normalized!!
    }
    fun filename(record:StrictObject)=record.sections["MARKDOWN"]?.get("MARKDOWN_FILENAME")?.let(::safeFilename) ?: "${record.id}.md"
    private fun safeFilename(input:String):String {
        val name=input.substringAfterLast('/').substringAfterLast('\\').replace(Regex("[<>:\"|?*\\p{Cntrl}]"),"_").trim().take(120)
        return (if(name.isBlank())"note" else name).let{if(it.endsWith(".md",true))it else "$it.md"}
    }
    fun body(record:StrictObject):String = record.sections["MARKDOWN"]?.get("MARKDOWN_BODY") ?: buildString {
        append("# ").append(record.title).append("\n\n")
        record.fields["OBJECT_SUMMARY"]?.takeUnless{it=="NONE"}?.let{append(it).append("\n\n")}
        record.sections["CONTENT"].orEmpty().forEach{(label,value)->if(value!="NONE"){
            append("## ").append(label.removePrefix("CONTENT_").lowercase().replaceFirstChar{it.uppercase()}).append("\n\n").append(value).append("\n\n")
        }}
    }
    fun exportNote(record:StrictObject):String {
        val props=record.sections["MARKDOWN"]?.get("MARKDOWN_PROPERTIES")?.takeUnless{it=="NONE"}?.let{properties(it).toMutableMap()} ?: linkedMapOf()
        props["openmine_format"]=1
        record.sections.filterKeys{it!="MARKDOWN"}.values.forEach{fields->fields.forEach{(label,value)->props["openmine_"+label.lowercase(Locale.ROOT)]=value}}
        props["title"]=record.title
        val oldTags=props["tags"];val oldAliases=props["aliases"]
        props["tags"]=record.fields["OBJECT_TAGS"].orEmpty().takeUnless{it=="NONE"}?.split(", ") ?: mutableListOf<String>()
        props["aliases"]=record.sections["CONTEXT_INDEX"]?.get("INDEX_ALIASES")?.takeUnless{it=="NONE"}?.split(", ") ?: mutableListOf<String>()
        if(oldTags!=null && OpenMineObjectFormat.canonicalList(list(oldTags))==record.fields["OBJECT_TAGS"])props["tags"]=oldTags
        if(oldAliases!=null && OpenMineObjectFormat.canonicalList(list(oldAliases))==record.sections["CONTEXT_INDEX"]?.get("INDEX_ALIASES"))props["aliases"]=oldAliases
        return "---\n"+yaml().dump(props).trimEnd()+"\n---\n"+body(record)
    }
}
