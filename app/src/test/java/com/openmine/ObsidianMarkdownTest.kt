package com.openmine

import org.junit.Assert.*
import org.junit.Test
import java.nio.file.Files

class ObsidianMarkdownTest {
    private val body="# Notes\n\nA **readable** note with [[Another note|label]], ![[photo.png]], and 日本語.\n\n- [ ] task\n\n```sh\n[END_OBJECT]\nOBJECT_TYPE: TOOL\n  echo hi\n```\n\n"
    private val note="---\ntitle: Notes\ntags: [Work, engineering]\naliases: [My Alias]\ncustom: keep me\n---\n"+body
    @Test fun preservesBodyWhitespaceFencesUnicodeAndWikilinksThroughStorage() {
        val record=ObsidianMarkdown.importNote("\uFEFF"+note.replace("\n","\r\n"),"Notes.md")
        assertEquals("KNOWLEDGE",record.type)
        assertEquals(body,record.sections["MARKDOWN"]!!["MARKDOWN_BODY"])
        val validated=OpenMineObjectFormat.validate(record.raw)
        assertTrue(validated.errors.toString(),validated.valid)
        assertEquals(body,validated.normalized!!.sections["MARKDOWN"]!!["MARKDOWN_BODY"])
    }
    @Test fun exportedNoteReimportsWithStableIdMetadataAndBody() {
        val record=ObsidianMarkdown.importNote(note,"Notes.md")
        val exported=ObsidianMarkdown.exportNote(record)
        assertTrue(exported.startsWith("---\n"));assertTrue(exported.endsWith(body))
        assertTrue(exported.contains("My Alias"));assertTrue(exported.contains("keep me"))
        val again=ObsidianMarkdown.importNote(exported,"Notes.md")
        assertEquals(record.id,again.id)
        assertEquals(record.fields,again.fields)
        assertEquals(body,ObsidianMarkdown.body(again))
    }
    @Test fun externalBodyEditsAreImportedRatherThanHiddenByOldMetadata() {
        val first=ObsidianMarkdown.importNote(note,"Notes.md")
        val edited=ObsidianMarkdown.exportNote(first).replace("A **readable**","An **edited**")
        val second=ObsidianMarkdown.importNote(edited,"Renamed.md")
        assertEquals(first.id,second.id)
        assertTrue(ObsidianMarkdown.body(second).contains("An **edited**"))
    }
    @Test fun repositoryIndexesBodyAndPreservesExistingRecordUntilExplicitUpdate() {
        val root=Files.createTempDirectory("obsidian-repo-").toFile()
        try{
            val repository=KnowledgeRepository(root)
            val record=ObsidianMarkdown.importNote("cobaltvault note\n","Note.md")
            assertTrue(repository.import(record.raw).valid)
            assertEquals(record.id,repository.search("cobaltvault").single().id)
            val edited=ObsidianMarkdown.importNote(ObsidianMarkdown.exportNote(record).replace("cobaltvault","editedvault"),"Note.md")
            assertFalse(repository.import(edited.raw).valid)
            assertEquals(record.raw,repository.inspect().records.single().raw)
            assertTrue(repository.update(record.id,edited.raw).valid)
            assertEquals(edited.id,KnowledgeRepository(root).search("editedvault").single().id)
            assertTrue(KnowledgeRepository(root).search("cobaltvault").isEmpty())
        }finally{root.deleteRecursively()}
    }
    @Test fun ordinaryNotesCannotBecomeToolsThroughUnownedProperties() {
        assertEquals("KNOWLEDGE",ObsidianMarkdown.importNote("---\nopenmine_object_type: TOOL\n---\necho hello\n","Tool.md").type)
    }
    @Test fun existingStructuredRecordsExportReadableContentWithoutLosingExecutionMetadata() {
        val imported=ObsidianMarkdown.importNote(note,"Notes.md")
        val sections=imported.sections.filterKeys{it!="MARKDOWN"}.toMutableMap()
        sections["OPEN_MINE_OBJECT"]=imported.fields+mapOf("OBJECT_TYPE" to "TOOL")
        sections["CONTENT"]=sections.getValue("CONTENT")+mapOf("CONTENT_PROCEDURE" to "printf 'hello: world'", "CONTENT_FACTS" to "Legacy fact")
        val old=OpenMineObjectFormat.validate(OpenMineObjectFormat.serialize(imported.copy(sections=sections))).normalized!!
        val exported=ObsidianMarkdown.exportNote(old)
        assertTrue(exported.contains("## Procedure"));assertTrue(exported.contains("Legacy fact"))
        val again=ObsidianMarkdown.importNote(exported,"tool.md")
        assertEquals(old.fields,again.fields)
        assertEquals(old.sections["CONTENT"],again.sections["CONTENT"])
    }
    @Test fun rejectsUnsafeDuplicateMalformedAndOversizedProperties() {
        for(input in listOf("---\ntitle: first\ntitle: second\n---\nbody","---\nx: !!java.net.URL [https://example.com]\n---\nbody","---\nx: &a hello\ny: *a\n---\nbody","---\ntitle: missing close\nbody","body\u0000", "x".repeat(1024*1024+1))) {
            assertTrue(input.take(60),runCatching{ObsidianMarkdown.importNote(input,"test.md")}.isFailure)
        }
    }
    @Test fun bodyEndMarkerCannotHideMissingRealTerminator() {
        val record=ObsidianMarkdown.importNote(body,"Note.md")
        assertFalse(OpenMineObjectFormat.validate(record.raw.removeSuffix("[END_OBJECT]\n")).valid)
    }
    @Test fun ownedNotesNeedTheirIdentityAndBodyLiteralPipeSurvives() {
        assertTrue(runCatching{ObsidianMarkdown.importNote("---\nopenmine_format: 1\n---\nbody", "Note.md")}.isFailure)
        val note=ObsidianMarkdown.importNote("|","Pipe.md")
        assertEquals("|",ObsidianMarkdown.body(OpenMineObjectFormat.validate(note.raw).normalized!!))
    }
    @Test fun plainSameFilenameHasStableIdentityAndSafeExportName() {
        assertEquals(ObsidianMarkdown.importNote("one","a.md").id,ObsidianMarkdown.importNote("two","a.md").id)
        assertEquals("a.md",ObsidianMarkdown.filename(ObsidianMarkdown.importNote("one","../../a.md")))
    }
}
