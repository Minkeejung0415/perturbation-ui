# myRIO live monitor integration

Authorized scope: integrate the verified bounded 10-second accelerometer SSH stream into Live Monitor with live XYZ plots and PC CSV recording. Keep sensor transport separate from experiment control. No deployment or hardware execution by agent.

Acceptance: simulation works without hardware; SSH errors and partial recordings are visible; CSVs never overwrite; UI remains responsive; disconnect/close releases local worker; no changes to perturbation selection or real-time execution. Tests cover parsing, recording, transport failures and UI simulation.
