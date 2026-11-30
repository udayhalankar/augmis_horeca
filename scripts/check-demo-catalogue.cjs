/* Public, read-only acceptance for this project's enriched India demo storefront. */
const fs=require('node:fs'),path=require('node:path');
const {chromium}=require('playwright');
const root=path.resolve(__dirname,'..'),baseURL='http://127.0.0.1:4000',slug='nexahoreca-india-demo';
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true});const context=await browser.newContext({baseURL,viewport:{width:1440,height:1000}});const errors=[];
 try{
  async function get(url){const r=await context.request.get(url);if(!r.ok())throw Error(url+' returned '+r.status());return r.json();}
  const categories=await get(`/api/public/stores/${slug}/categories`);if(categories.length!==34)throw Error('Expected 34 visible categories.');
  const products=await get(`/api/public/stores/${slug}/products`);if(products.total!==300)throw Error('Expected 300 visible products.');
  let checked=0;
  for(const category of categories){
   const result=await get(`/api/public/stores/${slug}/products?category=${category.id}`);
   if(!result.items.length||result.items.some(item=>item.images.length!==1))throw Error('Missing product photograph in '+category.name);
   const photo=await context.request.get('/api'+result.items[0].images[0].url);
   if(!photo.ok()||!photo.headers()['content-type']?.includes('image/webp'))throw Error('Published photo could not be downloaded for '+category.name);
   checked++;
  }
  const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));await page.goto('/shop/'+slug);
  await page.getByText('300 products',{exact:true}).waitFor();
  if(await page.locator('.shop-category-grid .shop-category').count()!==34)throw Error('Category tiles are capped or missing.');
  await page.locator('.shop-product').first().scrollIntoViewIfNeeded();
  await page.locator('.shop-product img').first().evaluate(img=>img.complete&&img.naturalWidth>0||new Promise((resolve,reject)=>{img.onload=()=>resolve(true);img.onerror=()=>reject(Error('Product image failed'));}));
  await page.screenshot({path:path.join(root,'artifacts/catalogue-photographic-desktop.png')});
  await page.setViewportSize({width:390,height:844});await page.reload();await page.getByText('300 products',{exact:true}).waitFor();
  if(!await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1))throw Error('Horizontal overflow on mobile.');
  await page.locator('.shop-product').first().scrollIntoViewIfNeeded();await page.screenshot({path:path.join(root,'artifacts/catalogue-photographic-mobile.png')});
  const result={categories:categories.length,visibleProducts:products.total,categoriesWithDownloadedPhotos:checked,categoryTiles:34,pageErrors:errors,mobileOverflow:false,businessRecordsChanged:false};fs.writeFileSync(path.join(root,'artifacts/catalogue-photography-browser.json'),JSON.stringify(result,null,2));
  if(errors.length)throw Error('Browser page errors.');console.log(JSON.stringify(result));
 }finally{await context.close();await browser.close();}
})().catch(e=>{console.error(e.message.split('\n')[0]);process.exit(1);});
