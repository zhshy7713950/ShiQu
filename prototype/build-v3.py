from pathlib import Path
def load(name): return Path(name).read_text()
html=load('index.html').replace('compare B community, C magazine, E native feed via ?variant=', 'review complete B + C navigation').replace('拾趣 · 设计评审','拾趣 · 第三版').replace('</style>',load('reader.css')+load('tabs.css')+'</style>')
app=load('app.js')
js=app.split('function VariantC')[0]+app[app.index('function phone'):app.index('function render(')]
js+=load('reader.js').split('function screen(')[0]+load('tabs.js')
js=js.replace("'read('+i+')')}", "'read('+i+');document.getElementById(\\'comments\\').scrollIntoView()')}")
html=html.replace('<script src="art.js"></script>','<script>'+load('art.js')+'</script>').replace('<script src="app.js"></script>','<script>'+js+'</script>')
Path('Shiqu-v3.html').write_text(html)
