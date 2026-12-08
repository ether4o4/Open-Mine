package com.openmine

internal object WorkspaceNavigation {
    // Persisted IDs stay stable; the retired Missions route is never reused.
    val workAreas=listOf(0,1,2,3,4,6,8,9,10)
    val bottomActions=listOf("chat","project","files","loadout")
    fun restoredScreen(value:Int)=if(value==5 || value !in 0..12)3 else value
    fun project(records:List<StrictObject>,id:String?)=records.firstOrNull{it.id==id && it.type=="PROJECT"}
}
