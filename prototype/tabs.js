Object.assign(paths,{
clock:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2',
radio:'M2 8h20v12H2zM2 8L20 2M5 12h5m-5 4h5m9-2a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
disk:'M3 3h18v18H3zM3 12h18M6 8h2m-2 9h2m5-9h5m-5 9h5',
plane:'M2 11L22 2l-8 20-4-8-8-3M10 14L22 2',
tool:'M21 5l-5 5-3-3 5-5Q9 1 10 11L2 19l3 3 8-8Q23 15 21 5Z',
rss:'M4 4a16 16 0 0 1 16 16M4 10a10 10 0 0 1 10 10M7 19a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
folder:'M2 6q0-2 2-2h5l3 3h8q2 0 2 2v9q0 2-2 2H4q-2 0-2-2Z',
tune:'M3 7h4m6 0h8M3 17h9m6 0h3M13 7a3 3 0 1 1-6 0 3 3 0 1 1 6 0M18 17a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
book:'M12 6Q6 3 2 5v14q6-2 10 1 4-3 10-1V5Q17 3 12 6v14',
sort:'M6 3v18l-4-4m4 4 4-4M18 21V3l-4 4m4-4 4 4',
shuffle:'M3 6h3c5 0 7 12 12 12h3l-3-3m3 3-3 3M3 18h3q2 0 4-3m4-6q2-3 4-3h3l-3-3m3 3-3 3'
})
const planet=`<svg viewBox="0 0 180 160"><g transform="rotate(20 100 100)"><circle cx="108" cy="110" r="72" fill="#347dbc"/><g fill="none" stroke="#9edcec"><ellipse cx="108" cy="110" rx="36" ry="72"/><path d="M36 110h144M46 75h124M46 145h124M108 38v144"/></g><path fill="#89d4a4" d="M49 70l18-14 20-7 7 13-7 9 4 7-18 13-6 12-13-1-12-16zm20 34 22 5 17 12-7 14-10 5-1 14-12 10-2-26-10-15zm44-25 17-12 10-15 22 12 13 20-16 4-9 13-14-7-12 5-15-6zm4 25 21-4 9 12 12 4-9 12-3 13-17 8-3-19-12-5z"/></g><path d="M4 107Q31 64 47 85C67 116 -8 89 81 43" stroke="#254e6f" stroke-width="2" stroke-dasharray="4 5" fill="none"/><path d="M49 31L132 9 86 63 80 44Z" fill="#fff"/><path fill="#ef6741" d="M80 44L132 9 91 47 86 63Z"/><g fill="#ffcb2e"><path d="M25 20l4 11 11 4-11 4-4 11-4-11-11-4 11-4zM151 19l2 8 8 2-8 2-2 8-2-8-8-2 8-2Z"/></g></svg>`
const avatar=`<svg width="62" height="62" viewBox="0 0 64 64"><circle cx="32" cy="32" r="32" fill="#ffcf26"/><path d="M9 34C9 0 55 0 55 34" fill="none" stroke="#25231f" stroke-width="4"/><g fill="#25231f"><rect x="5" y="28" width="10" height="19" rx="5"/><rect x="49" y="28" width="10" height="19" rx="5"/><ellipse cx="24" cy="32" rx="2.5" ry="4"/><ellipse cx="40" cy="32" rx="2.5" ry="4"/></g><path d="M25 41q7 9 14 0" fill="none" stroke="#24211f" stroke-width="3" stroke-linecap="round"/></svg>`
let panel='',folder=0,reverse=false,rank=0,query='',seen=new Set([0,1]),prefs=new Set(['自动加载图片','显示原文链接'])
saved=new Set([1,2,0,3])
const colors=['#dbf1ff','#ffead9','#e5e2ff','#d9f4e8'],ink=['#287aab','#c76825','#6a58c3','#21826c'],glyph=['plane','tool','radio','disk']
const thumb=i=>image(i)||`<div class="thumb" style="background:${colors[i]};color:${ink[i]}">${icon(glyph[i],33)}</div>`
const jump=s=>{panel=s;query='';render()}
const rows=(ids,hot=false)=>ids.map((i,j)=>open(i).replace('<article','<article class="item"')+(hot?'<i>0'+(j+1)+'</i>':thumb(i))+`<div><b> ${titles[i].replace('桌面天气站','<span class="unit">桌面天气站</span>')}</b><small>${src[i]} · ${hot?counts[i]+' 条讨论':topics[i]}</small></div>${hot?thumb(i):save(i)}</article>`).join('')
const sub=s=>'<header class="sub">'+btn(icon('back'),"jump('')")+'<span>'+s+'</span></header>'
function discover(){
return head('发现').replace('go(1)',"jump('搜索')")+`<section class="hub"><div class="banner" onclick="read(Math.floor(Math.random()*4))">${planet}<h2>随便看看</h2>偶遇一篇意想不到的好文${btn(icon('shuffle',17)+'随机探索','read(Math.floor(Math.random()*4))')}</div>
<div class="box"><h3>探索频道</h3><div class="grid">${topics.map((s,i)=>btn(`<span class="badge" style="background:${colors[i]};color:${ink[i]}">${icon(glyph[i],24)}</span>`+s,"jump('"+s+"')")).join('')}</div></div>
<div class="box list"><h3 class="row">大家在聊${btn('换一批 '+icon('shuffle',15),'rank=1-rank;render()','end')}</h3>${rows(rank?[0,2,1]:[3,1,0],true)}</div></section>`
}
function library(){
let ids=[...saved].filter(i=>!folder||(folder===1?[1,3]:[0,2]).includes(i))
if(reverse)ids.reverse()
return head('收藏').replace('go(1)',"jump('搜索收藏')")+`<section class="hub"><div class="shelves">${['工具与折腾','世界见闻'].map((s,j)=>btn(`<span class="row" style="color:${ink[j+1]}">${icon('folder',26)}<small class="end">${[...saved].filter(i=>i%2!==j).length} 篇</small></span>`+s,'folder=folder==='+ (j+1)+'?0:'+(j+1)+';render()',folder===j+1?'selected':'')).join('')}</div><div class="box list"><h3 class="row">${folder?['','工具与折腾','世界见闻'][folder]:'全部收藏'}<small>${ids.length}</small>${btn((reverse?'最早收藏':'最近收藏')+icon('sort',16),'reverse=!reverse;render()','end')}</h3>${rows(ids)||'<p class="empty">还没有收藏，点帖子上的书签就能保存。</p>'}</div></section>`
}
const pref=(k,s,n='')=>btn(icon(k,21)+s+'<small class="end '+(s==='极空间 Z2S'?'online':'')+'">'+n+'</small>'+icon('next',15),"jump('"+s+"')",'row pref')
function mine(){return '<header>我的'+btn(icon('tune'),"jump('阅读偏好')")+'</header><section class="hub"><div class="account"><div class="row">'+avatar+'<div><h2>拾趣读者</h2><small>今天也有新发现</small></div></div><div class="stats">'+['最近读过','我的收藏','喜欢'].map((s,i)=>btn('<b>'+[seen,saved,liked][i].size+'</b>'+s,i===1?'go(2)':"jump('"+s+"')")).join('')+'</div></div><div class="box prefs">'+pref('clock','阅读历史')+pref('heart','我的喜欢')+pref('book','阅读偏好')+'</div><div class="box prefs">'+pref('disk','极空间 Z2S','已连接')+pref('rss','信息源','3 个')+pref('spark','AI 翻译与摘要','未启用')+'</div><div class="box prefs">'+pref('tune','兴趣与屏蔽')+'</div><p class="muted">设计预览 · 设备状态与内容均为模拟数据</p></section>'}
function filterRows(q){
 query=q
 document.querySelectorAll('.item').forEach(el=>el.hidden=!el.textContent.toLowerCase().includes(q.trim().toLowerCase()))
 document.querySelector('.empty').hidden=!!document.querySelector('.item:not([hidden])')
}
function subview(){
let search=panel.startsWith('搜索'),ids=search?(tab===2?[...saved]:[0,1,2,3]):panel.includes('喜欢')?[...liked]:['最近读过','阅读历史'].includes(panel)?[...seen]:topics.includes(panel)?[topics.indexOf(panel)]:null
let opts={'阅读偏好':['自动加载图片','大号正文字体'],'兴趣与屏蔽':topics.map(t=>'隐藏「'+t+'」'),'信息源':['海岸手记','V2EX','Show HN'],'极空间 Z2S':['容器运行正常','上次更新 · 5 分钟前'],'AI 翻译与摘要':['未配置模型，当前展示原文']}[panel]
return sub(panel)+'<section class="hub"><div class="box">'+(ids?(search?'<label class="finder">'+icon('search',18)+'<input type="search" placeholder="搜索标题、来源或频道" oninput="filterRows(this.value)"></label>':'')+rows(ids)+'<p class="empty" '+(ids.length?'hidden':'')+'>'+(search?'没有找到相关内容':'这里还没有内容')+'</p>':opts.map(s=>['阅读偏好','兴趣与屏蔽'].includes(panel)?btn(s+'<small class="end">'+(prefs.has(s)?'已开启':'关闭')+'</small>',"toggle('"+s+"',prefs)",'row pref'):'<div class="row pref">'+s+'</div>').join(''))+'</div>'+(opts?'<p class="muted">仅供界面预览，未连接真实服务。</p>':'')+'</section>'
}
function content(){
 if(panel)return subview()
 if(tab)return [null,discover,library,mine][tab]()
 let ids=[[0,1,2,3],[1,0,3,2],[3,1,0,2]][mode].filter(i=>!prefs.has('隐藏「'+topics[i]+'」'))
 return VariantB(ids).replace('go(1)',"go(1);jump('搜索')").replace('</section>',(ids.length?'':'<div class="box">频道已全部隐藏，可在「我的」调整。</div>')+'</section>')
}
function screen(){
 let base=phone(0).replace('B　即刻风 · 社区',['首页','发现','收藏','个人中心'][tab])
 return id<0?base:base.slice(0,base.indexOf('<header')).replace('class="B"','class="reader"')+reader()+'</main>'
}
function render(y=0){
 document.body.className=(sheet?'sheet ':'')+(prefs.has('大号正文字体')?'large ':'')+(!prefs.has('自动加载图片')?'noart':'')
 document.body.innerHTML=sheet?[0,1,2,3].map(t=>{tab=t;return screen()}).join(''):screen()
 let input=document.querySelector('input')
 if(input){input.value=query;filterRows(query);input.focus()}
 document.querySelector('section').scrollTop=y
}
function toggle(i,set){
 const top=document.querySelector('section').scrollTop
 if(set.has(i))set.delete(i)
 else if(set===saved)saved=new Set([i,...saved])
 else set.add(i)
 render(top)
}
let positions=[0,0,0,0]
function go(t){if(!panel)positions[tab]=document.querySelector('section').scrollTop;panel=query='';tab=t;id=-1;render(positions[t])}
function read(i){
 if(i<0&&history.state?.post!=null){history.back();return}
 if(i>=0){offset=document.querySelector('section').scrollTop;seen=new Set([i,...seen]);history.pushState({post:i},'','#post-'+i)}
 id=i;render(i<0?offset:0)
}
onpopstate=()=>{id=history.state?.post??-1;render(id<0?offset:0)}
onkeydown=e=>{if(e.key==='Escape'){if(id>=0)read(-1);else if(panel)jump('')}}
id=history.state?.post??-1
render()
