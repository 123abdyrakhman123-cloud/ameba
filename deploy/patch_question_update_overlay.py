from pathlib import Path


def replace_once(path: Path, old: str, new: str) -> None:
    source = path.read_text(encoding="utf-8")
    occurrences = source.count(old)
    if occurrences != 1:
        raise RuntimeError(f"Expected one patch target in {path}, found {occurrences}")
    path.write_text(source.replace(old, new, 1), encoding="utf-8")


schema = Path("/app/webapp_schema.py").read_text(encoding="utf-8")
if "capture_question_bank_updates" not in schema:
    raise RuntimeError("Question update startup hook is missing from base image")

main = Path("/app/web_main.py").read_text(encoding="utf-8")
if "Import skipped; preserving existing questions" not in main:
    raise RuntimeError("PredGAK startup guard is missing from base image")

replace_once(
    Path("/app/web_static/app.js"),
    """    const [dashboard, progress, rating] = await Promise.all([
        api('GET', '/api/dashboard'), api('GET', '/api/progress'), api('GET', '/api/leaderboard'),
    ]);""",
    """    const [dashboard, progress, rating, announcements] = await Promise.all([
        api('GET', '/api/dashboard'), api('GET', '/api/progress'), api('GET', '/api/leaderboard'),
        api('GET', '/api/announcements').catch(() => ({ announcements: [] })),
    ]);""",
)

replace_once(
    Path("/app/web_static/app.js"),
    """    const content = `
        <section class=\"dashboard-hero\">""",
    """    const announcementsHtml = (announcements.announcements || []).map(item => `<section class=\"info-box info\"><strong>${escapeHTML(item.title)}</strong><div style=\"white-space:pre-line\">${escapeHTML(item.body)}</div></section>`).join('');
    const content = `${announcementsHtml}
        <section class=\"dashboard-hero\">""",
)

replace_once(
    Path("/app/web_static/index.html"),
    "/static/app.js?v=practice-navigation-20261207",
    "/static/app.js?v=question-updates-20261209",
)
