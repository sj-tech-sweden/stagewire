// Which live section a widget draws from (issue #199). The screens and the view editor's preview
// both use this, so a preview shows what a screen will show. Sections are named by the server
// (api/app/domains/display/live.py).
export function liveForType(type, live) {
  const sections = live || {};
  if (type === 'ontime_clock') return sections.ontime || null;
  if (type === 'shure_health') return sections.shure || null;
  // Meter levels (issue #341) arrive as their own section, many times a second, and are never cached.
  if (type === 'mixer_status') {
    return sections.mixer ? { ...sections.mixer, levels: sections.mixer_levels || null } : null;
  }
  if (type === 'freeshow_context') return sections.freeshow || null;
  if (type === 'line_check') {
    return {
      mixer: sections.mixer || null,
      shure: sections.shure || null,
      levels: sections.mixer_levels || null,
      // the running line-check checklist (issue #344): which channels have been heard
      check: sections.line_check?.running ? sections.line_check : null,
    };
  }
  if (type === 'changeover') return sections.changeover || null;
  if (type === 'custom_fields') return sections.custom || null;
  if (type === 'link_health') return sections.link || null;
  if (type === 'mic_plan') {
    return {
      ontime: sections.ontime || null,
      schedule: sections.schedule || null,
      link: sections.link || null,
    };
  }
  if (type === 'ontime_rundown') return sections.rundown || null;
  return null;
}
