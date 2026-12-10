import os,time,sqlite3,hashlib,hmac,json,asyncio
from urllib.parse import parse_qsl
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI,Request,HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import Response,FileResponse
from io import BytesIO
from PIL import Image,ImageDraw,ImageFont
from aiogram import Bot,Dispatcher
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup,InlineKeyboardButton,WebAppInfo,InlineQueryResultPhoto,InlineQueryResultCachedPhoto,BufferedInputFile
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
    await m.answer('✨ Узнайте, как прошёл ваш год!\nОткройте свою историю года. Часть показателей смоделирована.',reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='Смотреть итоги года',web_app=WebAppInfo(url=URL))],[InlineKeyboardButton(text='💝 Поддержать проект',url='https://t.me/kocetu')]]))
with db() as c:
    c.execute('CREATE TABLE IF NOT EXISTS shares(uid INTEGER PRIMARY KEY)')
    c.execute('CREATE TABLE IF NOT EXISTS finished(uid INTEGER PRIMARY KEY)')
@dp.message(Command('panel'))
async def panel(m):
    if m.from_user.id==ADMIN:
        await m.answer('Управление Novera',reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='Открыть админ-панель',web_app=WebAppInfo(url=URL.rstrip('/')+'/admin.html'))]]))
@dp.message(Command('admin'))
async def admin(m):
    if m.from_user.id!=ADMIN:return
    return await panel(m)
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
    with db() as c: shared=bool(c.execute('SELECT 1 FROM shares WHERE uid=?',(uid,)).fetchone())
    return {'user':u,'page':page,'ads':ads,'shared':shared}
@app.post('/api/progress/{page}')
async def progress(r:Request,page:int):
    u=auth(r)
    if not 0<=page<30:raise HTTPException(400)
    with db() as c:
        if page>15 and not c.execute('SELECT 1 FROM shares WHERE uid=?',(u['id'],)).fetchone():raise HTTPException(403,'Нажмите Отправить друзьям')
        if c.execute('SELECT 1 FROM ads WHERE stage<? AND ends>? AND id NOT IN (SELECT ad FROM done WHERE uid=?)',(page,time.time(),u['id'])).fetchone():raise HTTPException(403,'Выполните рекламное задание')
        c.execute('UPDATE users SET page=? WHERE uid=?',(page,u['id']))
        if page==29:c.execute('INSERT OR IGNORE INTO finished VALUES(?)',(u['id'],))
    return {'ok':True}
@app.post('/api/ad/{aid}')
async def verify(r:Request,aid:int):
    uid=auth(r)['id']
    with db() as c:a=c.execute('SELECT * FROM ads WHERE id=? AND ends>?',(aid,time.time())).fetchone()
    if not a:return {'ok':True}
    if a['kind']=='bot':return {'ok':False,'reason':'unsupported'}
    if a['kind']!='bot':
        try:
            member=await bot.get_chat_member(a['target'],uid)
            if not (member.status in ('member','administrator','creator') or (member.status=='restricted' and member.is_member)):return {'ok':False}
        except Exception:return {'ok':False,'reason':'check_failed'}
    with db() as c:c.execute('INSERT OR IGNORE INTO done VALUES(?,?)',(uid,aid))
    return {'ok':True}
share_photo_id=None
@app.post('/api/share')
async def share(r:Request):
    uid=auth(r)['id']
    photo=URL.rstrip('/')+'/cover.png'
    keyboard=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='Открыть итоги года',url='https://t.me/NoveraResultsBot')]])
    global share_photo_id
    if not share_photo_id:
        path=Path(__file__).parent/'web'/'brand.jpg'
        msg=await bot.send_photo(int(os.getenv('MEDIA_CHAT_ID',str(ADMIN))),BufferedInputFile(path.read_bytes(),filename='brand.jpg'))
        share_photo_id=msg.photo[-1].file_id
        try:await bot.delete_message(msg.chat.id,msg.message_id)
        except Exception:pass
    result=InlineQueryResultCachedPhoto(id='recap2026',photo_file_id=share_photo_id,caption='Посмотри свои итоги года в Telegram!',reply_markup=keyboard)
    prepared=await bot.save_prepared_inline_message(user_id=uid,result=result,allow_user_chats=True,allow_group_chats=True,allow_bot_chats=True,allow_channel_chats=True)
    with db() as c:c.execute('INSERT OR IGNORE INTO shares VALUES(?)',(uid,))
    return {'id':prepared.id}
def admin_auth(r):
    if auth(r)['id']!=ADMIN:raise HTTPException(403)
@app.get('/api/admin')
async def admin_data(r:Request):
    admin_auth(r)
    with db() as c:
        stats={t:c.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ('users','shares','finished','done')}
        ads=[dict(x) for x in c.execute('SELECT a.*, (SELECT count(*) FROM done WHERE ad=a.id) AS completed FROM ads a')]
    return {'stats':stats,'ads':ads}
@app.post('/api/admin/ad')
async def admin_add(r:Request):
    admin_auth(r);d=await r.json()
    try:
        target=int(d['target']);stage=int(d['stage']);hours=float(d['hours'])
        if stage not in (6,23) or not 0<hours<=8760:raise ValueError()
        chat=await bot.get_chat(target);me=await bot.get_me();member=await bot.get_chat_member(target,me.id)
        if member.status not in ('administrator','creator'):raise ValueError()
        if not chat.username:raise ValueError()
        with db() as c:c.execute('INSERT INTO ads(target,kind,stage,ends) VALUES(?,?,?,?)',('@'+chat.username,'channel',stage,int(time.time()+hours*3600)))
    except Exception:raise HTTPException(400,'Проверьте ID, публичную ссылку и права администратора бота')
    return {'ok':True}
@app.delete('/api/admin/ad/{aid}')
async def admin_delete(r:Request,aid:int):
    admin_auth(r)
    with db() as c:c.execute('DELETE FROM ads WHERE id=?',(aid,))
    return {'ok':True}
broadcast_status={'running':False,'sent':0,'failed':0}
@app.get('/api/admin/broadcast')
async def broadcast_get(r:Request):
    admin_auth(r);return broadcast_status
@app.post('/api/admin/broadcast')
async def broadcast_start(r:Request):
    admin_auth(r);d=await r.json()
    if broadcast_status['running']:raise HTTPException(409,'Рассылка уже запущена')
    msg=str(d.get('text','')).strip();photo=str(d.get('photo','')).strip();title=str(d.get('button','')).strip();link=str(d.get('url','')).strip()
    if not msg or len(msg)>(1024 if photo else 4096) or bool(title)!=bool(link) or (link and not link.startswith('https://')) or (photo and not photo.startswith('https://')):raise HTTPException(400,'Проверьте текст и HTTPS ссылки')
    keyboard=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=title,url=link)]]) if title else None
    with db() as c:uids=[x[0] for x in c.execute('SELECT uid FROM users')]
    broadcast_status.update(running=True,sent=0,failed=0)
    async def run():
        try:
            for uid in uids:
                try:
                    if photo:await bot.send_photo(uid,photo,caption=msg,reply_markup=keyboard)
                    else:await bot.send_message(uid,msg,reply_markup=keyboard)
                    broadcast_status['sent']+=1
                except Exception:broadcast_status['failed']+=1
                await asyncio.sleep(.08)
        finally:broadcast_status['running']=False
    asyncio.create_task(run());return {'ok':True,'total':len(uids)}
def card(uid=None):
    im=Image.new('RGB',(720,1280));d=ImageDraw.Draw(im)
    for y in range(1280):
        t=y/1280;d.line((0,y,720,y),fill=(int(100-65*t),int(65-42*t),int(170-100*t)))
    def label(y,s,size):
        f=ImageFont.truetype('DejaVuSans-Bold.ttf',size)
        d.text((360,y),s,font=f,anchor='mm',fill='white')
    label(100,'Novera Result',48);label(220,'2026',100)
    d.ellipse((250,320,470,540),fill='#ffd34d');d.ellipse((300,390,318,408),fill='#302040');d.ellipse((402,390,420,408),fill='#302040');d.polygon([(340,420),(380,420),(360,445)],fill='#f18c35')
    label(610,'Твой год в Telegram',38)
    if uid is not None:
        def val(i,a,b):
            n=2166136261
            for ch in f'{uid}:2026:{i}':n=((n^ord(ch))*16777619)&0xffffffff
            n^=n>>16;n=(n*0x85ebca6b)&0xffffffff;n^=n>>13;n=(n*0xc2b2ae35)&0xffffffff;n^=n>>16
            return a+n%(b-a+1)
        label(730,f'{val(3,18000,180000):,} сообщений'.replace(',',' '),38)
        label(830,f'{val(4,80,800)} часов',38)
        label(930,f'{val(12,200,5000)} медиа',38)
        label(1040,'Смоделированные показатели',24)
    label(1190,'@NoveraResultsBot',30)
    out=BytesIO();im.save(out,format='JPEG',quality=92);return Response(out.getvalue(),media_type='image/jpeg',headers={'Cache-Control':'public, max-age=3600'})
@app.get('/cover.png')
async def cover():
    p=Path(__file__).parent/'web'/'brand.jpg'
    return Response(p.read_bytes(),media_type='image/jpeg') if p.exists() else card()
@app.get('/story/{uid}/{sig}.jpg')
async def story(uid:int,sig:str):
    if not hmac.compare_digest(sig,hmac.new(TOKEN.encode(),str(uid).encode(),hashlib.sha256).hexdigest()):raise HTTPException(403)
    return card(uid)
@app.get('/api/story')
async def story_link(r:Request):
    uid=auth(r)['id'];sig=hmac.new(TOKEN.encode(),str(uid).encode(),hashlib.sha256).hexdigest()
    return {'url':URL.rstrip('/')+f'/story/{uid}/{sig}.png'}
@app.get('/')
async def index():
    return FileResponse(Path(__file__).parent/'web'/'index.html',headers={'Cache-Control':'no-store, max-age=0'})
app.mount('/',StaticFiles(directory=Path(__file__).parent/'web',html=True),name='web')
if __name__=='__main__':
    import uvicorn
    uvicorn.run(app,host='0.0.0.0',port=int(os.getenv('PORT','3000')))
