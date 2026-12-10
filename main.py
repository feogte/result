import os,time,sqlite3,hashlib,hmac,json,asyncio
from urllib.parse import parse_qsl
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI,Request,HTTPException
from fastapi.staticfiles import StaticFiles
from aiogram import Bot,Dispatcher
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup,InlineKeyboardButton,WebAppInfo
TOKEN=os.getenv('TELEGRAM_TOKEN') or os.environ['BOT_TOKEN']
URL=os.getenv('APP_URL') or 'https://bot-1796929563-9324-fegote.bothost.tech/'
ADMIN=8872934046
bot=Bot(TOKEN);dp=Dispatcher()
def db():
    c=sqlite3.connect(os.getenv('DB_PATH','result.db'));c.row_factory=sqlite3.Row;return c
with db() as c:
    c.executescript('CREATE TABLE IF NOT EXISTS users(uid INTEGER PRIMARY KEY,seen INTEGER,page INTEGER DEFAULT 0); CREATE TABLE IF NOT EXISTS ads(id INTEGER PRIMARY KEY AUTOINCREMENT,target TEXT,kind TEXT,stage INTEGER,ends INTEGER); CREATE TABLE IF NOT EXISTS done(uid INTEGER,ad INTEGER,PRIMARY KEY(uid,ad));')
def touch(uid):
    with db() as c:c.execute('INSERT INTO users(uid,seen) VALUES(?,?) ON CONFLICT(uid) DO UPDATE SET seen=excluded.seen',(uid,int(time.time())))
def auth(r):
    p=dict(parse_qsl(r.headers.get('X-Telegram-Init-Data','')));sig=p.pop('hash','')
    key=hmac.new(b'WebAppData',TOKEN.encode(),hashlib.sha256).digest()
    expected=hmac.new(key,'\n'.join(f'{k}={v}' for k,v in sorted(p.items())).encode(),hashlib.sha256).hexdigest()
    try:
        if not hmac.compare_digest(sig,expected) or abs(time.time()-int(p['auth_date']))>86400:raise ValueError()
        u=json.loads(p['user']);touch(u['id']);return u
    except Exception:raise HTTPException(401,'Откройте через Telegram')
@dp.message(Command('start'))
async def start(m):
    touch(m.from_user.id)
    await m.answer('✨ Узнайте, как прошёл ваш год!\nОткройте развлекательные итоги Telegram.',reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='Смотреть итоги года',web_app=WebAppInfo(url=URL))],[InlineKeyboardButton(text='💝 Поддержать проект',url='https://t.me/kocetu')]]))
@dp.message(Command('admin'))
async def admin(m):
    if m.from_user.id!=ADMIN:return
    with db() as c:
        n=c.execute('SELECT count(*) FROM users').fetchone()[0]
        rows=c.execute('SELECT a.*, (SELECT count(*) FROM done WHERE ad=a.id) AS completed FROM ads a').fetchall()
    await m.answer(f'Пользователей: {n}\nРеклама:\n'+'\n'.join(f"{r['id']}: {r['target']} | этап {r['stage']} | осталось {max(0,(r['ends']-int(time.time()))//60)} мин | выполнено {r['completed']}" for r in rows)+'\n/addad @channel channel 6 24\n/delad ID')
@dp.message(Command('addad'))
async def add(m):
    if m.from_user.id!=ADMIN:return
    try:
        _,target,kind,stage,hours=m.text.split()
        if not(target.startswith('@') and target[1:].replace('_','').isalnum() and kind in ('channel','group','bot') and int(stage) in (6,23) and 0<float(hours)<=8760):raise ValueError()
        with db() as c:c.execute('INSERT INTO ads(target,kind,stage,ends) VALUES(?,?,?,?)',(target,kind,int(stage),int(time.time()+float(hours)*3600)))
        await m.answer('Добавлено')
    except Exception:await m.answer('Формат: /addad @channel channel 6 24')
@dp.message(Command('delad'))
async def delete(m):
    if m.from_user.id!=ADMIN:return
    try:
        with db() as c:c.execute('DELETE FROM ads WHERE id=?',(int(m.text.split()[1]),))
        await m.answer('Удалено')
    except Exception:await m.answer('Формат: /delad ID')
@asynccontextmanager
async def lifespan(app):
    await bot.delete_webhook()
    task=asyncio.create_task(dp.start_polling(bot,handle_signals=False,close_bot_session=False))
    try:yield
    finally:
        task.cancel();await asyncio.gather(task,return_exceptions=True);await bot.session.close()
app=FastAPI(lifespan=lifespan)
@app.get('/api/state')
async def state(r:Request):
    u=auth(r);uid=u['id']
    with db() as c:
        page=c.execute('SELECT page FROM users WHERE uid=?',(uid,)).fetchone()[0]
        ads=[dict(x) for x in c.execute('SELECT * FROM ads WHERE ends>? AND id NOT IN (SELECT ad FROM done WHERE uid=?)',(time.time(),uid))]
    return {'user':u,'page':page,'ads':ads}
@app.post('/api/progress/{page}')
async def progress(r:Request,page:int):
    u=auth(r)
    if not 0<=page<30:raise HTTPException(400)
    with db() as c:c.execute('UPDATE users SET page=? WHERE uid=?',(page,u['id']))
    return {'ok':True}
@app.post('/api/ad/{aid}')
async def verify(r:Request,aid:int):
    uid=auth(r)['id']
    with db() as c:a=c.execute('SELECT * FROM ads WHERE id=? AND ends>?',(aid,time.time())).fetchone()
    if not a:return {'ok':True}
    if a['kind']!='bot':
        try:
            member=await bot.get_chat_member(a['target'],uid)
            if member.status in ('left','kicked') or (member.status=='restricted' and not member.is_member):return {'ok':False}
        except Exception:return {'ok':False}
    with db() as c:c.execute('INSERT OR IGNORE INTO done VALUES(?,?)',(uid,aid))
    return {'ok':True}
app.mount('/',StaticFiles(directory=Path(__file__).parent/'web',html=True),name='web')
if __name__=='__main__':
    import uvicorn
    uvicorn.run(app,host='0.0.0.0',port=int(os.getenv('PORT','3000')))
