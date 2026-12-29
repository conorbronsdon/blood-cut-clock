// Generate the cover and motion loop with Node, resvg and FFmpeg.
// Run from the repository root. See docs/art.md.
const {Resvg} = require('@resvg/resvg-js')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const {execFileSync} = require('node:child_process')

const cream = '#fff1d9', coral = '#ff3e39'
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'cut-clock-'))
const F = n => n.toFixed(2)
function frame(t) {
  const a = ['<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="640" viewBox="0 0 1280 640">']
  const draw = el => a.push(el)
  function line(x,y,z,w,color,width=1) {
    draw(`<path d="M${F(x)} ${F(y)}L${F(z)} ${F(w)}" stroke="${color}" stroke-width="${width}"/>`)
  }
  function label(x,y,s,size,fill=cream) {
    draw(`<text x="${x}" y="${y}" font-size="${size}" font-weight="bold" fill="${fill}" font-family="Consolas, DejaVu Sans Mono, monospace">${s}</text>`)
  }
  draw(`<defs>
    <radialGradient id="glow"><stop stop-color="#4d1119"/><stop offset="1" stop-color="#100e12"/></radialGradient>
    <linearGradient id="red" x2="0" y2="1"><stop stop-color="#ff7955"/><stop offset=".42" stop-color="#ff382f"/><stop offset="1" stop-color="#9f0424"/></linearGradient>
    <clipPath id="dial"><circle r="203"/></clipPath>
  </defs><rect width="1280" height="640" fill="#100e12"/><circle cx="962" cy="313" r="390" fill="url(#glow)"/>`)
  // A 60-division dial surrounds a waveform cut on the bias.
  draw('<g transform="translate(961 316)">')
  for (const r of [218,257,266,284]) draw(`<circle r="${r}" fill="none" stroke="#65222a" stroke-width="${r===218?2:0.8}"/>`)
  for(let i=0;i<120;i++) {
    const rad=i*Math.PI/60, x=Math.cos(rad),y=Math.sin(rad)
    const r=i%10===0?224:i%2===0?235:241
    line(x*r,y*r,x*248,y*248,i%10===0?cream:i%2===0?'#fc594a':'#9d3234',i%10===0?4:2)
  }
  draw('<g clip-path="url(#dial)"><rect x="-204" y="-204" width="408" height="408" fill="url(#red)"/>')
  for(let i=0;i<41;i++) draw(`<circle r="${10+i*5}" fill="none" stroke="#500616" opacity=".28" stroke-width="1.3"/>`)
  for(let i=-41;i<=41;i++) {
    const x=i*5
    const w=0.5+0.5*Math.sin(0.13*x+2*Math.PI*t)
    const h=6+Math.abs(Math.sin(i*83.75)+0.6*Math.cos(i*0.64))*(16+55*w)
    line(x,-h,x,h,'#240e17',3.5)
  }
  draw('<path d="M65 -215H93L-70 215H-98Z" fill="#100e12"/></g>')
  const phase = Math.PI * 2 * t
  draw(`<g transform="rotate(${t*360-41})"><path d="M-3 42L0 -246L3 42Z" fill="${cream}"/><circle cy="-234" r="6" fill="${cream}"/></g>
    <circle r="25" fill="#120e12" stroke="${cream}" stroke-width="2"/><circle r="9" fill="${coral}"/></g>`)
  // The two rows are stretched to a fixed measure for condensed display faces.
  function title(y,s,width,fill) {
    const font = 'Impact, Anton, sans-serif'
    const text = `<text y="200" font-size="181" font-family="${font}" fill="${fill}">${s}</text>`
    const sample = new Resvg(`<svg xmlns="http://www.w3.org/2000/svg" width="1800" height="250">${text}</svg>`).getBBox()
    draw(`<g transform="translate(62 ${y}) scale(${width/sample.width} ${155/sample.height}) translate(${-sample.x} ${-sample.y})">${text}</g>`)
  }
  title(123,'BLOOD',415,cream)
  title(300,'CUT CLOCK',590,coral)
  label(63,81,'VIDEO  /  AUDIO  /  CAPTIONS',22)
  line(424,74,649,74,'#933335',2)
  label(62,521,'Catch a one-sample error after a cut.',26)
  for(let i=0;i<70;i++){
    const x=64+i*8.5
    line(x,561,x,561+(i%10===0?20:9),i>=20&&i<30?coral:'#826860',2)
  }
  const cursor=64+585*(1-Math.cos(phase))/2
  line(cursor,551,cursor,590,cream,3)
  draw('</svg>')
  return new Resvg(a.join('')).render()
}
const still = frame(0)
fs.writeFileSync('docs/social-preview.png',still.asPng())
if (!process.argv.includes('--still')) {
  for(let i=0;i<60;i++) {
    const image=i===0?still:frame(i/60)
    fs.writeFileSync(path.join(tmp,i+'.png'),image.asPng())
  }
  execFileSync('ffmpeg',['-v','error','-y','-framerate','10','-i',path.join(tmp,'%d.png'),
    '-filter_complex','split[a][b];[a]palettegen=max_colors=144[p];[b][p]paletteuse=dither=none:diff_mode=rectangle',
    '-loop','0','docs/banner.gif'])
  for(let i=0;i<60;i++)fs.unlinkSync(path.join(tmp,i+'.png'))
}
fs.rmdirSync(tmp)
