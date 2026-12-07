# Verify RISER recorder marker delivery

1. Wait for marker discovery before playback, keep trial markers volatile, and surface delivery failures through the RISER session only after checking bag finalization.
2. Add automated tests for marker discovery, durability, and finalized versus missing bag behavior.
3. Rerun the filmed development Gazebo two-trial sequence. Read the actual marker payloads and archive the recording and bags.
