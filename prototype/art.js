function coast(){
let s=41,r=()=> (s=s*16807%2147483647)/2147483647,rep=(n,f)=>Array.from({length:n},(_,i)=>f(i)).join('')
return `<svg viewBox="0 0 800 840" preserveAspectRatio="xMidYMid slice" width="100%" height="100%">
<defs>
<linearGradient id="sky" x2="0" y2="1"><stop stop-color="#599fad"/><stop offset=".46" stop-color="#ffd399"/><stop offset=".65" stop-color="#ff935f"/></linearGradient>
<linearGradient id="sea" x2=".1" y2="1"><stop stop-color="#67b2ad"/><stop offset="1" stop-color="#075477"/></linearGradient>
<filter id="grain"><feTurbulence baseFrequency=".59" numOctaves="3" stitchTiles="stitch"/></filter>
</defs>
<path fill="url(#sky)" d="M0 0H800V840H0Z"/>
<circle cx="557" cy="321" r="89" fill="#fff4c1"/>
<g fill="#fff1c6" opacity=".7">${rep(24,i=>`<ellipse cx="${r()*950-75}" cy="${155+r()*230}" rx="${20+r()*105}" ry="${r()*3}"/>`)}</g>
<path fill="#bd8272" d="M0 293L98 316 183 375 228 367 350 426 390 432H0 M800 330L725 350 650 408 583 432H800"/>
<path fill="#586c80" d="M0 300L85 340 132 385 220 399 300 437H0 M800 364L740 385 703 421 645 435H800"/>
<path fill="url(#sea)" d="M0 428H800V840H0Z"/>
${rep(380,i=>{let x=r()*800,y=r()*360;return `<path stroke="${Math.abs(x-545)<r()*(65+y*.25)?'#ffdf96':i%3?'#c4e7cb':'#136578'}" opacity=".72" stroke-width="${1+r()*3}" d="M${x} ${428+y}h${3+r()*52}"/>`})}
<g fill="#153e50"><path d="M0 315L65 345 95 380 138 391 180 422 237 434 248 447 0 459 M800 390L760 414 738 440 677 457 800 471"/></g>
<g fill="#193443">${rep(6,i=>`<path transform="translate(${i*155-42} 0)" d="M0 690V534H156V690H139V625A61 61 0 0 0 17 625V690Z"/>`)}</g>
<path stroke="#e79c65" stroke-width="5" d="M0 537H800"/>
<g stroke="#173344" fill="none" stroke-width="2">${rep(5,i=>`<path d="M${i*203+25} 540v-129m-9 16h48m-25 0q95 16 203 0"/>`)}</g>
${rep(3,i=>`<g transform="translate(${155+i*156} 474)"><rect width="154" height="59" rx="7" fill="#132f40"/><rect width="154" height="51" y="3" rx="5" fill="#f4532e"/><path fill="#ffdda2" d="M1 9h152v28H1z"/>${rep(7,j=>`<rect fill="#183e4a" x="${6+j*21}" y="12" width="16" height="21" rx="2"/>`)}<path stroke="#ffba6a" d="M1 46h152"/></g>`)}
<path fill="#092f3c" d="M0 410L74 439 141 529 228 566 342 695 436 778 598 745 721 581 800 560V840H0"/>
${rep(86,i=>{let x=r()*800,y=500+Math.min(x,800-x)*.92+r()*110;return `<path fill="${['#19494d','#0b3844','#092d3c'][i%3]}" transform="translate(${x} ${y}) scale(${.3+r()})" d="M0 -93L-13 -44 -6 -47 -25 -17 -12 -21 -32 10H32L12 -21 25 -17 6 -47 13 -44Z"/>`})}
<g fill="none" stroke="#153a47" stroke-width="3"><path d="M276 292q12 -2 20 7 9 -13 24 -14m27 -20q7 0 13 5 3 -8 13 -9m-139 54q8 0 11 4 6 -8 12 -7"/></g>
<path filter="url(#grain)" opacity=".23" d="M0 0H800V840H0Z"/></svg>`}
function desk(){return `<svg viewBox="0 0 320 240" width="100%" height="100%" preserveAspectRatio="xMidYMid slice"><defs><linearGradient id="wall" x2=".9" y2=".5"><stop stop-color="#9b9075"/><stop offset=".6" stop-color="#ede2c7"/><stop offset=".61" stop-color="#c6b797"/><stop offset="1" stop-color="#b7aa90"/></linearGradient></defs><path fill="url(#wall)" d="M0 0H320V240H0Z"/><path fill="#bc8551" d="M0 176L320 147V240H0"/><path fill="#674628" d="M45 208L243 168 320 193 181 215Z"/><g transform="translate(52 40) rotate(-5 95 78)"><rect width="209" height="155" rx="12" fill="#34352d"/><rect width="198" height="155" rx="12" fill="#191c18"/><rect x="10" y="10" width="178" height="132" rx="3" fill="#ebe8d7"/><text x="25" y="52" font-family="monospace" font-size="21">SAT / 09:41</text><path d="M24 64H173" stroke="black"/><text x="23" y="119" font-size="50" font-family="Georgia">21°</text><circle cx="141" cy="100" r="21" fill="#24251f"/><circle cx="150" cy="91" r="18" fill="#ebe8d7"/></g></svg>`}
