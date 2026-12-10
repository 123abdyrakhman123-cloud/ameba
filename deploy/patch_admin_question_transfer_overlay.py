"""Add safe question-bank transfer controls to the current production web image."""

import ast
from pathlib import Path
import sys


def replace_once(source, old, new, label):
    count = source.count(old)
    if count != 1:
        raise ValueError(f"{label}: expected one anchor, found {count}")
    return source.replace(old, new, 1)


server_path, admin_js_path, admin_css_path, admin_html_path = map(Path, sys.argv[1:5])
server = server_path.read_text()
if "async def handle_admin_question_move(" in server:
    raise SystemExit("Question transfer overlay is already present")

handlers = r'''

def _admin_subject_destinations():
    from faculty_catalog import FACULTIES

    destinations = []
    known = set()

    def visit(nodes, path):
        for node in nodes or ():
            name = node.get("name") or node.get("key", "")
            if node.get("type") == "subject":
                key = node["key"]
                if key in known:
                    continue
                known.add(key)
                destinations.append({
                    "subject_key": key,
                    "subject_name": name,
                    "group_label": " → ".join(path),
                    "path": " → ".join([*path, name]),
                })
            else:
                visit(node.get("children", ()), [*path, name])

    for faculty in FACULTIES.values():
        faculty_name = faculty.get("name", "Факультет")
        for course, nodes in faculty.get("subjects", {}).items():
            visit(nodes, [faculty_name, f"{course} курс"])

    try:
        conn = _db_conn()
        try:
            existing = conn.execute(
                "SELECT DISTINCT subject FROM questions WHERE subject IS NOT NULL"
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        existing = []
    for (key,) in existing:
        if key in known:
            continue
        name = str(key).replace("_", " ").capitalize()
        destinations.append({
            "subject_key": key, "subject_name": name,
            "group_label": "Другие предметы", "path": f"Другие предметы → {name}",
        })
    return destinations


async def handle_admin_question_destinations(request):
    if not require_admin(request):
        return error_response("Forbidden", 403)
    return json_response({"destinations": _admin_subject_destinations()})


async def handle_admin_question_move(request):
    if request.app.get(WEB_SETTINGS_KEY) is not None:
        _require_same_origin(request)
    if not require_admin(request):
        return error_response("Forbidden", 403)
    try:
        question_id = int(request.match_info.get("id"))
        data = await request.json()
    except (TypeError, ValueError, json.JSONDecodeError):
        return error_response("Invalid request")

    if not isinstance(data, dict):
        return error_response("Invalid request")
    destination_subject = str(data.get("destination_subject") or "").strip().lower()
    destination = next(
        (item for item in _admin_subject_destinations()
         if item["subject_key"].lower() == destination_subject),
        None,
    )
    if destination is None:
        return error_response("Invalid destination")

    def _move():
        conn = _db_conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            cursor = conn.cursor()
            row = cursor.execute(
                "SELECT subject, question FROM questions WHERE id=?", (question_id,)
            ).fetchone()
            if row is None:
                conn.rollback()
                return {"status": 404, "error": "Question not found"}

            source_subject, question_text = row
            if source_subject.lower() == destination_subject:
                conn.rollback()
                return {"status": 400, "error": "Question is already in this subject"}

            candidates = cursor.execute(
                "SELECT question FROM questions WHERE LOWER(subject)=?", (destination_subject,)
            ).fetchall()
            normalize = lambda text: " ".join((text or "").split()).casefold()
            if any(normalize(candidate[0]) == normalize(question_text) for candidate in candidates):
                conn.rollback()
                return {"status": 409, "error": "Duplicate question in destination"}

            cursor.execute("UPDATE questions SET subject=? WHERE id=?", (destination_subject, question_id))
            cursor.execute("UPDATE question_history SET subject=? WHERE question_id=?", (destination_subject, question_id))
            cursor.execute("UPDATE web_google_history SET subject=? WHERE question_id=?", (destination_subject, question_id))
            cursor.execute(
                "INSERT OR IGNORE INTO question_cycle_seen(provider, account_key, subject, question_id, shown_at) "
                "SELECT provider, account_key, ?, question_id, shown_at FROM question_cycle_seen WHERE question_id=?",
                (destination_subject, question_id),
            )
            cursor.execute(
                "DELETE FROM question_cycle_seen WHERE LOWER(subject)=? AND question_id=?",
                (source_subject.lower(), question_id),
            )
            conn.commit()
            return {"status": 200, "source_subject": source_subject}
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    result = await _run_in_executor(asyncio.get_event_loop(), _move)
    if result["status"] != 200:
        return error_response(result["error"], result["status"])
    return json_response({
        "success": True, "source_subject": result["source_subject"],
        "destination_subject": destination_subject, "destination_path": destination["path"],
    })
'''
server = replace_once(server, "\n\nasync def handle_admin_analytics(request):", handlers + "\n\nasync def handle_admin_analytics(request):", "admin transfer handlers")
server = replace_once(
    server,
    '    app.router.add_get("/api/admin/user-data", handle_web_admin_user_data)\n'
    '    app.router.add_get("/api/admin/questions", handle_admin_questions)',
    '    app.router.add_get("/api/admin/user-data", handle_web_admin_user_data)\n'
    '    app.router.add_get("/api/admin/question-destinations", handle_admin_question_destinations)\n'
    '    app.router.add_post("/api/admin/question/{id}/move", handle_admin_question_move)\n'
    '    app.router.add_get("/api/admin/questions", handle_admin_questions)',
    "web admin routes",
)
ast.parse(server)
server_path.write_text(server)

admin_js = admin_js_path.read_text()
admin_js = replace_once(admin_js, "function editQuestion(q) {", "async function editQuestion(q) {", "question editor async")
admin_js = replace_once(
    admin_js,
    "    const options = [q.option1, q.option2, q.option3, q.option4, q.option5, q.option6];\n",
    "    const options = [q.option1, q.option2, q.option3, q.option4, q.option5, q.option6];\n"
    "    const catalog = await api('GET', '/api/admin/question-destinations');\n"
    "    const groups = new Map();\n"
    "    for (const item of catalog.destinations || []) {\n"
    "        if (item.subject_key === q.subject) continue;\n"
    "        if (!groups.has(item.group_label)) groups.set(item.group_label, []);\n"
    "        groups.get(item.group_label).push(item);\n"
    "    }\n"
    "    const destinationOptions = [...groups].map(([label, items]) =>\n"
    "        `<optgroup label=\"${esc(label)}\">${items.map(item => `<option value=\"${esc(item.subject_key)}\" data-path=\"${esc(item.path)}\">${esc(item.subject_name)}</option>`).join('')}</optgroup>`\n"
    "    ).join('');\n",
    "question destination options",
)
admin_js = replace_once(
    admin_js,
    '<div class="toolbar" style="margin-top:12px"><button class="button primary">Сохранить</button><button type="button" id="cancelEdit" class="button">Назад к списку</button></div></form>`;',
    '<div class="toolbar" style="margin-top:12px"><button class="button primary">Сохранить</button><button type="button" id="cancelEdit" class="button">Назад к списку</button><button type="button" id="openQuestionMove" class="button">↪ Перенести в другой предмет</button></div>'
    '<section id="questionMovePanel" class="move-panel" hidden><label class="label" for="questionMoveDestination">Куда перенести вопрос</label>'
    '<select id="questionMoveDestination" class="field">${destinationOptions}</select><p id="questionMovePath" class="muted"></p>'
    '<div class="toolbar"><button type="button" id="confirmQuestionMove" class="button primary">Перенести вопрос</button><button type="button" id="cancelQuestionMove" class="button">Отмена</button></div></section></form>`;',
    "question transfer panel",
)
admin_js = replace_once(
    admin_js,
    "    document.getElementById('cancelEdit').onclick = () => showQuestions(document.getElementById('questionSearch')?.value || '');\n",
    "    document.getElementById('cancelEdit').onclick = () => showQuestions(document.getElementById('questionSearch')?.value || '');\n"
    "    const movePanel = document.getElementById('questionMovePanel');\n"
    "    const moveSelect = document.getElementById('questionMoveDestination');\n"
    "    const updateMovePath = () => { document.getElementById('questionMovePath').textContent = moveSelect.selectedOptions[0]?.dataset.path || ''; };\n"
    "    document.getElementById('openQuestionMove').onclick = () => { movePanel.hidden = false; updateMovePath(); };\n"
    "    document.getElementById('cancelQuestionMove').onclick = () => { movePanel.hidden = true; };\n"
    "    moveSelect.onchange = updateMovePath;\n"
    "    document.getElementById('confirmQuestionMove').onclick = async event => {\n"
    "        const button = event.currentTarget;\n"
    "        const selected = moveSelect.selectedOptions[0];\n"
    "        if (!selected) { message('Выберите предмет', true); return; }\n"
    "        if (!window.confirm(`Перенести вопрос #${q.id} сюда?\\n\\n${selected.dataset.path}\\n\\nID и история прохождения сохранятся.`)) return;\n"
    "        button.disabled = true;\n"
    "        try { await api('POST', `/api/admin/question/${q.id}/move`, {destination_subject: moveSelect.value}); message('Вопрос перенесён'); await showQuestions(); }\n"
    "        catch (error) { message(error.message, true); }\n"
    "        finally { button.disabled = false; }\n"
    "    };\n",
    "question move interactions",
)
admin_js_path.write_text(admin_js)

admin_css = admin_css_path.read_text()
admin_css += "\n.move-panel{display:grid;gap:10px;margin-top:14px;padding:14px;border:1px solid #dce3dc;border-left:4px solid #7fc83f;border-radius:5px;background:#fbfcfa}.move-panel[hidden]{display:none}.move-panel .toolbar{margin:0}\n"
admin_css_path.write_text(admin_css)

admin_html = admin_html_path.read_text()
admin_html = replace_once(admin_html, "admin.css?v=9", "admin.css?v=10", "admin CSS cache key")
admin_html = replace_once(admin_html, "admin.js?v=10", "admin.js?v=11", "admin JS cache key")
admin_html_path.write_text(admin_html)
print("Applied admin question transfer overlay")
