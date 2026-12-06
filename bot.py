# bot.py
import asyncio
import uuid
import threading
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from functools import wraps
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes
import config
import admin_system as adm
from combo_bomber import ComboBomber

# --- Fake Web Server for Render Port Binding ---
def run_dummy_server():
    port = int(os.environ.get("PORT", 8080))
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Bot is alive!")
        def log_message(self, format, *args):
            pass 
    httpd = HTTPServer(('0.0.0.0', port), Handler)
    httpd.serve_forever()

threading.Thread(target=run_dummy_server, daemon=True).start()
# -----------------------------------------------

combo = ComboBomber(config.COMBO_ACCOUNTS)

def admin_only(f):
    @wraps(f)
    async def w(update, ctx):
        if not adm.is_admin(update.effective_user.id):
            return await update.message.reply_text("admin only.")
        return await f(update, ctx)
    return w

def not_banned(f):
    @wraps(f)
    async def w(update, ctx):
        if adm.is_banned(update.effective_user.id):
            return await update.message.reply_text("banned.")
        return await f(update, ctx)
    return w

async def cmd_start(update, ctx):
    u = update.effective_user
    adm.touch(u.id, u.username)
    u_data = adm.get(u.id)
    tier = u_data.get("tier", "free") if u_data else "free"
    limit = "4 hours" if tier in ("premium", "admin") else "10 minutes"
    await update.message.reply_text(
        f"hey {u.first_name}\n\n"
        f"tier: **{tier}**\n"
        f"job limit: **{limit}**\n\n"
        f"/combo <phone> — start bombing\n"
        f"/status <jobid> — live status\n"
        f"/stop <jobid> — abort\n"
        f"/buy — premium info",
        parse_mode="Markdown")

async def cmd_help(update, ctx):
    adm.touch(update.effective_user.id, update.effective_user.username)
    is_adm = adm.is_admin(update.effective_user.id)
    is_prem = adm.is_premium(update.effective_user.id)
    limit_line = "4 hours" if is_prem else "10 minutes"
    t = (
        f"**Bomber** (tera limit: {limit_line})\n"
        f"/combo <phone> [minutes] — voice + SMS\n"
        f"/status <jobid>\n"
        f"/stop <jobid>\n"
        f"/buy — premium\n"
    )
    if is_adm:
        t += (
            "\n**Admin:**\n"
            "/grant <uid> [days]\n/revoke <uid>\n"
            "/ban <uid> / /unban <uid>\n/makeadmin <uid>\n"
            "/userinfo <uid>\n/listusers [n]\n/stats\n/broadcast <msg>\n"
        )
    await update.message.reply_text(t, parse_mode="Markdown")

async def cmd_buy(update, ctx):
    await update.message.reply_text("**Premium**\n\nfree: 10 min\npremium: 4 hr\n\nadmin se contact kar.")

@not_banned
async def cmd_combo(update, ctx):
    uid = update.effective_user.id
    adm.touch(uid, update.effective_user.username)
    if len(ctx.args) < 1:
        return await update.message.reply_text("use: /combo <phone> [minutes]")
    phone = ctx.args[0]
    if not phone.lstrip("+").isdigit() or len(phone.lstrip("+")) < 10:
        return await update.message.reply_text("valid phone number daal (10+ digits)")
    is_prem = adm.is_premium(uid)
    max_dur = config.PREMIUM_DURATION if is_prem else config.FREE_DURATION
    max_min = max_dur // 60
    if len(ctx.args) > 1:
        try: req_min = int(ctx.args[1])
        except ValueError: return await update.message.reply_text("minutes number hona chahiye")
        if req_min <= 0: return await update.message.reply_text("minutes > 0 hona chahiye")
        duration = min(req_min * 60, max_dur)
    else:
        duration = max_dur
    actual_min = duration // 60
    capped = ""
    if len(ctx.args) > 1 and int(ctx.args[1]) * 60 > max_dur:
        capped = f"\n⚠️ max {max_min} min limit. {actual_min} min kar diya."
    job_id = uuid.uuid4().hex[:8]
    adm.log_job(uid, job_id, "combo", phone, f"{actual_min}min")
    tier_text = "premium" if is_prem else "free"
    await update.message.reply_text(
        f"[{job_id}] COMBO START\n"
        f"target: `{phone}`\n"
        f"duration: **{actual_min} min**\n"
        f"tier: {tier_text}{capped}\n\n"
        f"/status {job_id} — live\n/stop {job_id} — abort", parse_mode="Markdown")
    asyncio.create_task(_run_combo_job(update, ctx, uid, phone, duration, job_id))

async def _run_combo_job(update, ctx, uid, phone, duration, job_id):
    last_update = [0]
    async def tick(job, remaining, res):
        if job["rounds"] - last_update[0] >= 15:
            last_update[0] = job["rounds"]
            try:
                await update.message.reply_text(
                    f"[{job_id}] live\nrounds: {job['rounds']}\nvoice: {job['voice_total']}\nsms: {job['sms_total']}\nremaining: {remaining//60}m {remaining%60}s")
            except Exception: pass
    try:
        result = await combo.bomb_timed(phone, duration, job_id, round_gap=config.ROUND_GAP, on_tick=tick)
        adm.end_job(job_id, "done")
        await update.message.reply_text(
            f"[{job_id}] DONE\nduration: {result['duration_actual']//60}m {result['duration_actual']%60}s\nrounds: {result['rounds']}\n**voice calls: {result['voice_calls']}**\n**sms otps: {result['sms_otps']}**", parse_mode="Markdown")
    except Exception as e:
        adm.end_job(job_id, "error")
        await update.message.reply_text(f"[{job_id}] error: {e}")

@not_banned
async def cmd_status(update, ctx):
    if not ctx.args: return await update.message.reply_text("use: /status <jobid>")
    s = combo.status(ctx.args[0])
    if not s: return await update.message.reply_text("job nahi mila")
    await update.message.reply_text(f"{ctx.args[0]}\nrounds: {s['rounds']}\nvoice: {s['voice_total']}\nsms: {s['sms_total']}\nremaining: {s['remaining']//60}m")

@not_banned
async def cmd_stop(update, ctx):
    if not ctx.args: return await update.message.reply_text("use: /stop <jobid>")
    ok = combo.stop(ctx.args[0])
    await update.message.reply_text("stopped" if ok else "job nahi mila")

@admin_only
async def cmd_grant(update, ctx):
    if not ctx.args: return await update.message.reply_text("use: /grant <uid> [days]")
    uid = int(ctx.args[0])
    days = int(ctx.args[1]) if len(ctx.args) > 1 else 0
    adm.touch(uid)
    adm.grant_premium(uid, days)
    w = "lifetime" if days == 0 else f"{days}d"
    await update.message.reply_text(f"✅ {uid} premium: **{w}**", parse_mode="Markdown")
    try: await ctx.bot.send_message(uid, f"🎉 premium unlocked ({w})")
    except Exception: pass

@admin_only
async def cmd_revoke(update, ctx):
    if not ctx.args: return await update.message.reply_text("use: /revoke <uid>")
    uid = int(ctx.args[0])
    adm.revoke_premium(uid)
    await update.message.reply_text(f"❌ {uid} premium band")

@admin_only
async def cmd_ban(update, ctx):
    if not ctx.args: return await update.message.reply_text("use: /ban <uid>")
    uid = int(ctx.args[0])
    adm.ban(uid)
    await update.message.reply_text(f"🚫 {uid} banned")

@admin_only
async def cmd_unban(update, ctx):
    adm.unban(int(ctx.args[0]))
    await update.message.reply_text("✅ unbanned")

@admin_only
async def cmd_makeadmin(update, ctx):
    uid = int(ctx.args[0])
    adm.set_admin(uid)
    await update.message.reply_text(f"👑 {uid} admin")

@admin_only
async def cmd_userinfo(update, ctx):
    uid = int(ctx.args[0])
    u = adm.get(uid)
    if not u: return await update.message.reply_text("not found")
    await update.message.reply_text(f"id: {uid}\ntier: {u['tier']}\nbanned: {u['banned']}")

@admin_only
async def cmd_listusers(update, ctx):
    n = int(ctx.args[0]) if ctx.args else 20
    us = adm.list_users(n)
    lines = [f"{'👑' if u['tier']=='admin' else ('⭐' if u['tier']=='premium' else '·')} {u['id']} ({u['tier']})" for u in us]
    await update.message.reply_text("\n".join(lines) or "empty")

@admin_only
async def cmd_stats(update, ctx):
    s = adm.stats()
    await update.message.reply_text(f"users: {s['users']}\npremium: {s['premium']}\nbanned: {s['banned']}")

@admin_only
async def cmd_broadcast(update, ctx):
    if not ctx.args: return await update.message.reply_text("use: /broadcast <msg>")
    msg = " ".join(ctx.args)
    sent = fail = 0
    for u in adm.list_users(10000):
        try: 
            await ctx.bot.send_message(u["id"], f"📢 {msg}")
            sent += 1
        except Exception: fail += 1
    await update.message.reply_text(f"sent={sent} fail={fail}")

async def post_init(app):
    await combo.start()
    adm.init()
    adm.touch(config.ROOT_ADMIN_ID, "root")
    adm.set_admin(config.ROOT_ADMIN_ID)

if __name__ == "__main__":
    # Render / Python 3.11 Event Loop Fix
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

    app = Application.builder().token(config.BOT_TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("buy", cmd_buy))
    app.add_handler(CommandHandler("combo", cmd_combo))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("stop", cmd_stop))
    app.add_handler(CommandHandler("grant", cmd_grant))
    app.add_handler(CommandHandler("revoke", cmd_revoke))
    app.add_handler(CommandHandler("ban", cmd_ban))
    app.add_handler(CommandHandler("unban", cmd_unban))
    app.add_handler(CommandHandler("makeadmin", cmd_makeadmin))
    app.add_handler(CommandHandler("userinfo", cmd_userinfo))
    app.add_handler(CommandHandler("listusers", cmd_listusers))
    app.add_handler(CommandHandler("stats", cmd_stats))
    app.add_handler(CommandHandler("broadcast", cmd_broadcast))
    
    # drop_pending_updates=True lagaya hai taaki purana conflict clear ho jaye
    app.run_polling(drop_pending_updates=True)
