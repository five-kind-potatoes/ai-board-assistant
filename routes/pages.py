"""화면(HTML) 라우트. 데이터는 각 화면의 JS가 /api/... 를 fetch해서 채워요."""
from flask import Blueprint, render_template

bp = Blueprint("pages", __name__)


@bp.get("/")
def field():
    return render_template("index.html", active="field")


@bp.get("/members/<member_id>")
def member(member_id):
    return render_template("member.html", active="field", member_id=member_id)


@bp.get("/today")
def today():
    return render_template("today.html", active="today")


@bp.get("/coretime")
def coretime():
    return render_template("coretime.html", active="coretime")


@bp.get("/posts")
def posts():
    return render_template("posts.html", active="posts")


@bp.get("/posts/new")
def post_new():
    return render_template("post_form.html", active="posts", post_id="")


@bp.get("/posts/<post_id>")
def post_detail(post_id):
    return render_template("post_detail.html", active="posts", post_id=post_id)


@bp.get("/posts/<post_id>/edit")
def post_edit(post_id):
    return render_template("post_form.html", active="posts", post_id=post_id)


@bp.get("/sprints")
def sprints():
    return render_template("sprints.html", active="sprints")


@bp.get("/manager")
def manager():
    return render_template("manager.html", active="manager")


@bp.get("/settings")
def settings():
    return render_template("settings.html", active="settings")
