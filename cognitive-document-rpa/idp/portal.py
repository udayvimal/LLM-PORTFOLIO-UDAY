"""A stand in for a legacy claims entry portal with no API.

Like many core insurance screens it only takes input through an HTML form,
wants dates as DD/MM/YYYY, amounts without commas and loss types in capitals.
That is exactly why an RPA bot is needed to key claims in.

Run:  python -m idp.portal   (serves http://127.0.0.1:5055)
"""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from flask import Flask, g, redirect, render_template_string, request

DB = Path(__file__).resolve().parent.parent / "data" / "portal.db"

PAGE = """<!doctype html><html><head><title>ClaimDesk 4.2</title><style>
body{font-family:Tahoma,Verdana,sans-serif;font-size:13px;background:#d4d0c8;margin:0}
.bar{background:#0a246a;color:#fff;padding:6px 10px;font-weight:bold}
.box{background:#ece9d8;border:2px outset #fff;margin:14px;padding:12px;width:640px}
td{padding:4px 8px} input,select{font-size:13px;width:260px} .err{color:#a00;font-weight:bold}
table.list{border-collapse:collapse;background:#fff} table.list td,table.list th{border:1px solid #999;padding:3px 8px}
</style></head><body><div class="bar">ClaimDesk 4.2 | Motor Claims Registration</div>{{ body|safe }}</body></html>"""

FORM = """<div class="box"><b>New Claim Entry</b>{% if error %}<p class="err" id="error">{{ error }}</p>{% endif %}
<form method="post" action="/claims/new"><table>
<tr><td>Policy No.</td><td><input id="policy_no" name="policy_no"></td></tr>
<tr><td>Insured Name</td><td><input id="insured_name" name="insured_name"></td></tr>
<tr><td>Date of Loss (DD/MM/YYYY)</td><td><input id="loss_date" name="loss_date"></td></tr>
<tr><td>Registration No.</td><td><input id="reg_no" name="reg_no"></td></tr>
<tr><td>Claim Amount (no commas)</td><td><input id="amount" name="amount"></td></tr>
<tr><td>Loss Type</td><td><select id="loss_type" name="loss_type"><option value="">-- select --</option>
<option>ACCIDENT</option><option>THEFT</option><option>FLOOD</option><option>FIRE</option></select></td></tr>
<tr><td>Remarks</td><td><input id="remarks" name="remarks"></td></tr>
</table><input type="submit" id="save" value="Save Claim" style="width:auto"></form></div>"""

DONE = """<div class="box"><b>Claim saved</b><p>Reference number: <span id="reference">{{ ref }}</span></p>
<a id="new" href="/claims/new">Enter another claim</a> | <a href="/">All claims</a></div>"""

LIST = """<div class="box"><b>Registered claims ({{ rows|length }})</b><br><br><table class="list">
<tr><th>Ref</th><th>Policy</th><th>Insured</th><th>Loss date</th><th>Amount</th><th>Type</th></tr>
{% for r in rows %}<tr><td>{{ r['ref'] }}</td><td>{{ r['policy_no'] }}</td><td>{{ r['insured_name'] }}</td>
<td>{{ r['loss_date'] }}</td><td>{{ r['amount'] }}</td><td>{{ r['loss_type'] }}</td></tr>{% endfor %}</table>
<br><a href="/claims/new">New claim</a></div>"""


def create_app(db_path: Path = DB) -> Flask:
    app = Flask(__name__)

    def db():
        if "db" not in g:
            g.db = sqlite3.connect(db_path)
            g.db.row_factory = sqlite3.Row
            g.db.execute("""create table if not exists claims (ref text primary key, policy_no text, insured_name text,
                            loss_date text, reg_no text, amount integer, loss_type text, remarks text)""")
        return g.db

    @app.teardown_appcontext
    def close(_):
        conn = g.pop("db", None)
        if conn:
            conn.close()

    def page(tpl, **kw):
        return render_template_string(PAGE, body=render_template_string(tpl, **kw))

    @app.get("/")
    def index():
        return page(LIST, rows=db().execute("select * from claims order by ref desc").fetchall())

    @app.get("/claims/new")
    def new():
        return page(FORM, error=None)

    @app.post("/claims/new")
    def save():
        f = request.form
        checks = [
            (re.fullmatch(r"POL-\d{6}", f.get("policy_no", "")), "Policy No. must look like POL-123456"),
            (f.get("insured_name", "").strip(), "Insured Name is required"),
            (re.fullmatch(r"\d{2}/\d{2}/\d{4}", f.get("loss_date", "")), "Date of Loss must be DD/MM/YYYY"),
            (re.fullmatch(r"[A-Z]{2}\d{2}[A-Z]{1,2}\d{4}", f.get("reg_no", "")), "Registration No. is invalid"),
            (f.get("amount", "").isdigit(), "Claim Amount must be digits only"),
            (f.get("loss_type") in {"ACCIDENT", "THEFT", "FLOOD", "FIRE"}, "Select a Loss Type"),
        ]
        for ok, message in checks:
            if not ok:
                return page(FORM, error=message), 422
        conn = db()
        ref = f"LGC-{conn.execute('select count(*) from claims').fetchone()[0] + 100001}"
        conn.execute("insert into claims values (?,?,?,?,?,?,?,?)", (ref, f["policy_no"], f["insured_name"], f["loss_date"],
                     f["reg_no"], int(f["amount"]), f["loss_type"], f.get("remarks", "")))
        conn.commit()
        return page(DONE, ref=ref)

    return app


if __name__ == "__main__":
    create_app().run(port=5055)
