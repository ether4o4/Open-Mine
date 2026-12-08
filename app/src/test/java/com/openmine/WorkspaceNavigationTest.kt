package com.openmine

import org.junit.Assert.*
import org.junit.Test

class WorkspaceNavigationTest {
    @Test fun workRailAndActionDockHaveDistinctResponsibilities(){
        assertTrue(2 in WorkspaceNavigation.workAreas)
        assertTrue(1 in WorkspaceNavigation.workAreas)
        assertFalse(5 in WorkspaceNavigation.workAreas)
        assertFalse(11 in WorkspaceNavigation.workAreas)
        assertFalse(12 in WorkspaceNavigation.workAreas)
        assertEquals(listOf("chat","project","files","loadout"),WorkspaceNavigation.bottomActions)
        assertFalse("connectors" in WorkspaceNavigation.bottomActions)
        assertEquals(3,WorkspaceNavigation.restoredScreen(5))
    }
    @Test fun currentProjectNeverFallsBackToAnUnselectedRecord(){
        val project=StrictObject(mapOf("OBJECT_ID" to "project.one","OBJECT_TYPE" to "PROJECT"),emptyMap(),"")
        val other=StrictObject(mapOf("OBJECT_ID" to "knowledge.one","OBJECT_TYPE" to "KNOWLEDGE"),emptyMap(),"")
        assertNull(WorkspaceNavigation.project(listOf(project),null))
        assertNull(WorkspaceNavigation.project(listOf(project),"missing"))
        assertNull(WorkspaceNavigation.project(listOf(other),other.id))
        assertEquals(project,WorkspaceNavigation.project(listOf(project),project.id))
    }
}
