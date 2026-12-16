from app.main import require_unified_user, render_home_page
from app.ui.theme import setup_page
from app.unified_config import legacy_identity
setup_page('Cinema Analytics — Trang chủ','🎬')
_,user=require_unified_user()
render_home_page(legacy_identity(user))
