// What ConsolePanel.vue shares with its tab components (#378): one injection key, so a tab split
// out of the panel reads the panel's state, drafts, savers and actions instead of owning a copy.
// The panel provides one object; each tab destructures the names its markup uses.
export const CONSOLE_PANEL = Symbol('console-panel');
