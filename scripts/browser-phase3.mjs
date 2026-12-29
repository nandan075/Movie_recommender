import { spawn } from "node:child_process";
import { mkdir, mkdtemp, readFile, writeFile } from "node:fs/promises";
import { join, resolve } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";

const chrome = process.env.CHROME_PATH || "C:/Program Files/Google/Chrome/Application/chrome.exe";
const origin = process.env.UI_URL || "http://localhost:5173";
const output = resolve(process.env.CINEMATCH_SCREENSHOTS ?? "artifacts/phase3-screenshots");
await mkdir(output, { recursive: true });
const profile = await mkdtemp(resolve("artifacts/phase3-chrome-"));
const args = ["--headless=new", "--remote-debugging-port=0", "--disable-background-networking", "--disable-gpu", "--no-first-run", "--renderer-process-limit=2", "--user-data-dir="+profile, "about:blank"];
if (process.argv.includes("--local-certificate") && new URL(origin).hostname === "localhost") args.unshift("--ignore-certificate-errors");
const browser=spawn(chrome,args,{stdio:"ignore",windowsHide:true});
let socket;
const wait=async(fn,label)=>{
 for(let i=0;i<200;i++){const result=await fn();if(result)return result;await sleep(150)}
 throw Error("Timed out waiting for "+label);
};
try{
 const port=await wait(async()=>{
  try{return (await readFile(join(profile,"DevToolsActivePort"),"utf8")).split("\n")[0]}catch{return false}
 },"Chrome startup");
 const tabs=await (await fetch("http://127.0.0.1:"+port+"/json/list")).json();
 socket=new WebSocket(tabs.find(t=>t.type==="page").webSocketDebuggerUrl);
 await new Promise((accept,reject)=>{socket.onopen=accept;socket.onerror=reject});
 const pending=new Map(),requests=[];
 let seq=0;
 socket.onmessage=({data})=>{
   const m=JSON.parse(data);
   if(m.method==="Network.responseReceived"){
     const url=new URL(m.params.response.url);
     if(url.pathname.startsWith("/api/v1/"))requests.push({path:url.pathname,status:m.params.response.status});
   }
   if(!pending.has(m.id))return;
   const {accept,reject}=pending.get(m.id);
   pending.delete(m.id);
   if(m.error||m.result?.exceptionDetails)reject(Error(JSON.stringify(m.error||m.result.exceptionDetails)));
   else accept(m.result);
 };
 const send=(method,params={})=>new Promise((accept,reject)=>{
   const id=++seq;pending.set(id,{accept,reject});socket.send(JSON.stringify({id,method,params}));
 });
 const js=async(expression)=>(await send("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true})).result.value;
 const q=JSON.stringify;
 const has=(value)=>wait(()=>js("document.body?.innerText.includes("+q(value)+")"),value);
 const selector=(expr)=>wait(()=>js("!!document.querySelector("+q(expr)+")"),expr);
 const click=(elements,label)=>js("Array.from(document.querySelectorAll("+q(elements)+")).find(e=>e.textContent.trim()==="+q(label)+").click()");
 const button=(label)=>click("button",label);
 const link=(label)=>click("a",label);
 const field=(name,v)=>js("(()=>{const el=document.querySelector("+q('[name="'+name+'"]')+"); const cls=el instanceof HTMLTextAreaElement?HTMLTextAreaElement:HTMLInputElement;Object.getOwnPropertyDescriptor(cls.prototype,'value').set.call(el,"+q(v)+");el.dispatchEvent(new Event('input',{bubbles:true}));})()");
 const route=(path)=>send("Page.navigate",{url:new URL(path,origin).toString()});
 const bounds=(width,height,mobile)=>send("Emulation.setDeviceMetricsOverride",{width,height,deviceScaleFactor:1,mobile});
 const fits=async()=>{if(await js("document.documentElement.scrollWidth>innerWidth"))throw Error("Horizontal overflow")};
 const snap=async(name)=>{
   const result=await send("Page.captureScreenshot",{format:"png"});
   await writeFile(join(output,name+".png"),Buffer.from(result.data,"base64"));
 };
 const show=async(path,heading)=>{await route(path);await has(heading)};
 const emailed="browser-"+crypto.randomUUID()+"@example.invalid";
 const password=crypto.randomUUID();
 await send("Network.enable");
 await send("Page.enable");
 // Screenshots exercise the artwork fallback and avoid embedding third-party images.
 if(!process.argv.includes("--allow-remote-art"))await send("Network.setBlockedURLs",{urls:["https://image.tmdb.org/*"]});
 await bounds(1360,900,false);
 await show("/","Popular movies");
 await selector("a.movie-card");
 await fits();
 await snap("home-desktop");
 await link("Discover");
 await selector('input[type="search"]');
 await field("q","Interstellar");
 await selector('ul[aria-label="Title suggestions"] li');
 await button("Apply filters");
 await has("Interstellar");
 await selector('section[aria-label="Search results"] .movie-card');
 await js("document.querySelector('section[aria-label=\"Search results\"] .movie-card').click()");
 await selector("h1");
 await has("Similar movies");
 const similarResult=await wait(()=>js("document.querySelector('section.block:last-child .movie-card')?'ready':document.querySelector('section.block:last-child [role=alert]')?'unavailable':''"),"similar response");
 if(similarResult==="unavailable"){
   console.log("The cold similar request was unavailable. Retrying through the UI.");
   await button("Try again");
 }
 await selector("section.block:last-child .movie-card");
 const moviePath=await js("location.pathname");
 await fits();
 await snap("movie-desktop");
 await link("Register");
 await field("displayName","Browser verifier");
 await field("email",emailed);
 await field("password",password);
 await button("Register");
 await has("Registration submitted.");
 await field("email",emailed);
 await field("password",password);
 await button("Sign in");
 await has("Change password");
 await field("genres","drama");
 await field("languages","en");
 await button("Save preferences");
 await has("Changes saved.");
 await field("bio","Verified profile");
 const profileSave=requests.length;
 await button("Save profile");
 await wait(()=>requests.slice(profileSave).some(r=>r.path==="/api/v1/users/me"&&r.status===200),"profile update response");
 await has("Changes saved.");
 await link("Watchlists");
 await field("name","Evening films");
 await button("Create watchlist");
 await has("Evening films");
 await field("name","Friday films");
 await button("Save watchlist");
 await has("Watchlist updated.");
 await show(moviePath,"Rate, review or save this movie");
 await js("document.querySelector('section details summary').click()");
 await field("rating","4.5");
 await button("Save rating");
 await has("Rating saved.");
 await field("review","Browser verification review");
 await button("Save review");
 await has("Review saved.");
 await field("review","Updated browser review");
 await button("Save review");
 await has("Updated browser review");
 await button("Remove review");
 await has("Review removed.");
 await button("Add favorite");
 await has("Favorite saved.");
 await button("Choose watchlist");
 await has("Add to Friday films");
 await button("Add to Friday films");
 await has("Added to watchlist.");
 await link("For you");
 await has("For you");
 await selector(".movie-card");
 await snap("recommendations-desktop");
 await bounds(390,844,true);
 await fits();
 await snap("recommendations-mobile");
 const logoutStart=requests.length;
 await button("Sign out");
 await wait(()=>requests.slice(logoutStart).some(r=>r.path.endsWith("/auth/logout")&&r.status===204),"logout response");
 await has("Sign in");
 await show("/login","Resume session");
 await field("email",emailed);
 await field("password",password);
 await button("Sign in");
 await has("Sign out");
 await link("Account");
 await wait(()=>js("document.querySelector('[name=bio]')?.value==='Verified profile'"),"persisted profile value");
 await link("Favorites");
 await selector(".plain-list a[href^='/movies/']");
 await show("/favorites","Favorites");
 await selector(".plain-list a[href^='/movies/']");
 if(!requests.some(r=>r.path.endsWith("/auth/refresh")&&r.status===200))throw Error("Session restoration missing");
 await fits();
 await show("/watchlists","Friday films");
 await link("Friday films");
 await selector(".plain-list a[href^='/movies/']");
 await fits();
 await button("Sign out");
 await show("/account","Resume session");
 console.log(JSON.stringify({verified:["home","autocomplete","filters","details","similar","registration","login","preferences","rate","review create/edit/delete","favorite","watchlist create/rename/add","personalized","desktop","mobile","logout","persistent data","session restoration","protected route"],screenshots:output,apiResponses:requests.length}));
 await send("Browser.close");
}finally{
 socket?.close();
 if(browser.exitCode===null)browser.kill();
}
