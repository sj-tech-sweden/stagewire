// What JobWorkspacePage.vue shares with the pieces of its template that were split into
// components (#378): one injection key. The page provides one object; each piece destructures the
// names its markup uses, so the markup reads the page's state as before.
export const WORKSPACE_PAGE = Symbol('workspace-page');
