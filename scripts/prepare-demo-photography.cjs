/* Optimize generated originals for the catalogue; originals remain unchanged. */
const fs=require('node:fs'),path=require('node:path'),sharp=require('sharp');
const root=path.resolve(__dirname,'..'),folder=path.join(root,'var/demo-india-v1/photography');
async function main(){
 const jobs=JSON.parse(fs.readFileSync(path.join(folder,'prompts.json'),'utf8'));
 const web=path.join(folder,'web');fs.mkdirSync(web,{recursive:true});
 const ready=[];
 for(const job of jobs){
  const source=path.join(folder,'originals',job.key+'.png'),target=path.join(web,job.key+'.webp');
  if(!fs.existsSync(source))continue;
  if(!fs.existsSync(target)||fs.statSync(target).mtimeMs<fs.statSync(source).mtimeMs)await sharp(source).resize({width:800,height:800,fit:'inside',withoutEnlargement:true}).webp({quality:86}).toFile(target);
  ready.push({...job,filename:job.key+'.webp',bytes:fs.statSync(target).size});
 }
 fs.writeFileSync(path.join(folder,'assets.json'),JSON.stringify({generator:'Built-in image_gen',use:'Illustrative AI-generated product-family demo photography',originals:'originals/*.png',web:'web/*.webp',ready},null,2));
 // Review-only contact sheets; never used as product images.
 for(let start=0;start<ready.length;start+=25){
  const group=ready.slice(start,start+25),tiles=[];
  for(let i=0;i<group.length;i++){
   const key=group[i].key;const thumb=await sharp(path.join(web,group[i].filename)).resize(180,180,{fit:'contain',background:'#fff'}).png().toBuffer();
   const label=Buffer.from(`<svg width="180" height="24"><rect width="180" height="24" fill="white"/><text x="5" y="17" font-size="13" font-family="Arial">${key}</text></svg>`);
   const left=(i%5)*180,top=Math.floor(i/5)*204;tiles.push({input:thumb,left,top},{input:label,left,top:top+180});
  }
  await sharp({create:{width:900,height:Math.ceil(group.length/5)*204,channels:3,background:'#fff'}}).composite(tiles).jpeg({quality:85}).toFile(path.join(folder,`review-${Math.floor(start/25)+1}.jpg`));
 }
 console.log(`Prepared ${ready.length}/${jobs.length} photographic assets; original PNGs preserved.`);
}
main().catch(e=>{console.error(e.message);process.exit(1);});
