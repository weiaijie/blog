import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {createServer} from 'node:http';
import {createRequire} from 'node:module';
import {extname, resolve, sep} from 'node:path';

const [normal, staged] = process.argv.slice(2);
assert.ok(normal && staged, 'Pass the roots of the two isolated builds');
const archivedV8 = await readFile(new URL('../../reports/2026-12-11-dec10-version-change/comparison.json',import.meta.url));
const require = createRequire(import.meta.url);
const {chromium} = require(process.env.PLAYWRIGHT_PACKAGE ?? 'playwright');
const mime = {'.js':'text/javascript','.css':'text/css','.html':'text/html; charset=utf-8'};

async function serverFor(directory) {
  const root = resolve(directory);
  const server = createServer(async (req,res)=>{
    try {
      const path = new URL(req.url,'http://127.0.0.1').pathname;
      if (/^\/api\/v[89]\/backtest\/data-change$/.test(path)) {
        // A real older report exercises the same renderer; it supplies no v9 market data.
        res.writeHead(200,{'Content-Type':'application/json'}).end(archivedV8);
        return;
      }
      const file = resolve(root,'.'+(path.endsWith('/')?path+'index.html':path));
      if (!file.startsWith(root+sep)) throw Error('Invalid fixture path');
      const body = await readFile(file);
      res.writeHead(200,{'Content-Type':mime[extname(file)]??'application/octet-stream'}).end(body);
    } catch {
      res.writeHead(404,{'Content-Type':'application/json'}).end('{"error":"此隔离测试不提供行情。"}');
    }
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  return {server,base:'http://127.0.0.1:'+server.address().port+'/workbench/'};
}

const browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});
const checks = [];
try {
  for (const [root, enabled] of [[normal,false],[staged,true]]) {
    const {server,base}=await serverFor(root);
    try {
      for (const width of [1440,390,320]) {
        const page=await browser.newPage({viewport:{width,height:980}});
        try {
          const requests=[];
          page.on('request', req=>requests.push(new URL(req.url()).pathname));
          await page.goto(base+'#/research');
          const dataset=page.getByRole('combobox',{name:'行情版本'});
          await dataset.waitFor();
          assert.equal(await dataset.inputValue(),enabled?'verified-2026-12-11':'verified-2026-12-10');
          assert.equal(await dataset.locator('option[value="verified-2026-12-11"]').count(),Number(enabled));
          assert.equal(await dataset.locator('option[value="verified-2026-12-10"]').count(),1);
          assert.equal(await dataset.locator('option[value="frozen-2026-10-30"]').count(),1);
          const optionPath='/api/'+(enabled?'v9':'v8')+'/backtest/options';
          assert.ok(requests.includes(optionPath));
          const version=enabled?'v9':'v8';
          const expected='/api/'+version+'/backtest/data-change';
          const wait=page.waitForResponse(res=>new URL(res.url()).pathname===expected);
          await page.goto(base+'#/changes/'+(enabled?'dec11':'dec10'));
          assert.ok((await wait).ok());
          await page.getByRole('heading',{name:'满期样本与开盘停牌'}).waitFor();
          assert.equal(await page.getByRole('link',{name:'12月9日 → 12月10日对比',exact:true}).count(),Number(enabled));
          if (!enabled) assert.ok(!requests.some(path=>path.startsWith('/api/v9/')));
          const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-window.innerWidth);
          assert.ok(overflow<=1);
          checks.push({width,mode:enabled?'staged':'default',version,comparisonEndpoint:expected,
                       originalFrozenSelectable:true,pageOverflow:overflow});
        } finally {
          await page.close();
        }
      }
    } finally {
      await new Promise(resolve=>server.close(resolve));
    }
  }
  console.log(JSON.stringify({testFixture:'published-v8-comparison',observedAt:new Date().toISOString(),checks},null,2));
} finally {
  await browser.close();
}
