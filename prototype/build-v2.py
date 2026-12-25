from pathlib import Path
def load(name): return Path(name).read_text()
html=load('index.html').replace('Three variants','B + C').replace('compare B community, C magazine, E native feed via ?variant=', 'B feed to C reader').replace('拾趣 · 设计评审','拾趣 · 第二版').replace('</style>',load('reader.css')+'</style>')
js=load('app.js').split('function render(')[0]
js=js[:js.index('function VariantC')]+js[js.index('function content'):]
js=js[:js.index('if(id>=0)')]+js[js.index('let ids='):]
js=js.replace('[VariantB,VariantC,VariantE][k](ids)','VariantB(ids)').replace("'read('+i+')')}", "'read('+i+');document.getElementById(\\'comments\\').scrollIntoView()')}")
js+=load('reader.js')
html=html.replace('<script src="art.js"></script>','<script>'+load('art.js')+'</script>').replace('<script src="app.js"></script>','<script>'+js+'</script>')
Path('Shiqu-v2.html').write_text(html)
