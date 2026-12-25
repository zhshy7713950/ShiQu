const counts=[42,86,17,136],faces=['⛵','🐱','📻','🐳']
const replies=[
['下次想坐在靠窗的位置，看海面慢慢变成金色。','我也走过这条小路。暮色里，桥下的海水像墨蓝色的玻璃。'],
['求分享刷新脚本，手上也有一台闲置的。','如果能加一行通勤时间就更好了。'],
['昨晚听到了冰岛的天气预报！','有些小镇的电台会直播当地球赛，连场边的加油声都听得很清楚。'],
['我投相册备份一票。家里人换过好几部手机，照片还都在一个地方。','一个给爸妈做的家庭食谱。每年过年把新学的菜添进去，现在已经有六十多道了。','局域网剪贴板，手机和电脑之间传一行字特别方便。']]
function reader(){
const i=id
return `${btn(icon('back',21),'read(-1)','back')}<section>${image(i)||'<div class="nopic">拾趣</div>'}
<div class="paper"><div class="kicker">${topics[i]} <span>/　${['TRAVEL','DIY','DISCOVERY','DISCUSSION'][i]}</span></div>
<h2>${i===0?'沿海慢车，去看一场<br>落进海里的日落':titles[i]}</h2>
<div class="by"><span class="avatar">${faces[i]}</span><b>${authors[i]}</b><small>·　${src[i]}</small><small class="end">${[2,1,4,3][i]} 小时前</small></div>
<p>${desc[i]}</p><p>${more[i]}</p>
${i===0?'<p>最后一节车厢拐进山里，桥上又空了。我们收起相机，沿着原路慢慢走回去。身后的海还亮着。</p>':''}
<h3 id="comments">精选讨论　<small>${counts[i]}</small></h3>
${replies[i].map((s,j)=>`<div class="reply"><b>${['松果','二两风','岛屿来信'][j]}</b>　<small>${[32,23,12][j]} 分钟前</small><p>${s}</p></div>`).join('')}</div></section>
<footer>${btn(icon('heart',21)+([386,172,95,62][i]+Number(liked.has(i))),'toggle('+i+',liked)',liked.has(i)?'saved':'')}${btn(icon('msg',21)+counts[i],"document.getElementById('comments').scrollIntoView({behavior:'smooth'})")}${btn(icon('save',20)+(saved.has(i)?'已收藏':'收藏'),'toggle('+i+',saved)',saved.has(i)?'saved':'')}</footer>`
}
function screen(i){
id=i
let base=phone(0).replace('B　即刻风 · 社区',i<0?'首页　·　即刻风':i===3?'帖子详情　·　纯文字':'帖子详情　·　大图')
return i<0?base:base.slice(0,base.indexOf('<header>')).replace('class="B"','class="reader"')+reader()+'</main>'
}
function render(y=0){
 document.body.className=sheet?'sheet':''
 document.body.innerHTML=sheet?[-1,0,3].map(screen).join(''):screen(id)
 const s=document.querySelector('section')
 if(tab===1&&id<0&&query){const input=s.querySelector('input');input.value=query;input.oninput()}
 s.scrollTop=y
}
let query=''
function toggle(i,set){set.has(i)?set.delete(i):set.add(i);render(document.querySelector('section').scrollTop)}
function go(t){tab=t;id=-1;query='';render()}
function read(i){
 if(i<0&&history.state?.post!=null){history.back();return}
 if(i>=0){offset=document.querySelector('section').scrollTop;query=document.querySelector('input')?.value||'';history.pushState({post:i},'','#post-'+i)}
 id=i;render(i<0?offset:0)
}
onpopstate=()=>{id=history.state?.post??-1;render(id<0?offset:0)}
onkeydown=e=>{if(e.key==='Escape'&&id>=0)read(-1)}
id=history.state?.post??-1
render()
