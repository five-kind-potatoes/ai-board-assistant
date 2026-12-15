"""기능별 라우트(Blueprint) 모음. 새 기능을 만들면 여기에 추가해요."""
from routes.agent import bp as agent_bp
from routes.core_times import bp as core_times_bp
from routes.manager import bp as manager_bp
from routes.pages import bp as pages_bp
from routes.posts import bp as posts_bp
from routes.project import bp as project_bp
from routes.records import bp as records_bp
from routes.sprints import bp as sprints_bp

ALL_BLUEPRINTS = [pages_bp, project_bp, records_bp, core_times_bp, posts_bp, sprints_bp, manager_bp, agent_bp]
