"use strict";
const $ = id => document.getElementById(id);
let session=null, book=null, view="vault", dirty=false, saving=false, autosaveTimer=null, toastTimer=null, changeCounter=0, conflict=false, units="in", comparison=null, previewUrl=null;
let editorMode="page", pageEnds=[], pageIndex=0, pageMappedBody=null, pageMappedLayout=null, pageStale=false, pageRequest=0, pageLoading=false;
let uploadMax=20*1024*1024;
let pendingView=null, pendingFind=false, navEpoch=0, openingBook=false;
const fields=["width","height","inside","outside","top","bottom"];
const checks=["mirror","numbers","toc","chapter_break"];
const runningFields=["header_text","footer_text","header_align","footer_align"];
const names={vault:"My books",editor:"Manuscript",format:"Page layout",dialogue:"Dialogue & bulk edits",reader:"Reading view",history:"Draft history",export:"Preview & export"};
function toast(message,bad=false){const el=$("toast");el.textContent=message;el.classList.toggle("bad",bad);el.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.hidden=true,bad?9500:6500);}
function status(message,bad=false){$("save-status").textContent=message;$("save-status").classList.toggle("error-state",bad);}
async function api(url,options={}){
 const headers=new Headers(options.headers||{});
 if(options.method && options.method!=="GET" && session)headers.set("X-CSRF-Token",session.csrf);
 if(options.body && !(options.body instanceof FormData))headers.set("Content-Type","application/json");
 const r=await fetch(url,{...options,headers,credentials:"same-origin",cache:"no-store"});
 if(!r.ok){let data;try{data=await r.json();}catch{data={};}const detail=typeof data.detail==="string"?data.detail:Array.isArray(data.detail)?data.detail.map(x=>x.msg).join("; "):"Request failed. Try again.";
 const err=new Error(detail);err.status=r.status;throw err;}
 return r;
}
async function json(url,options){return (await api(url,options)).json();}
function showLogin(){resetPages();resetFeatureBook(null);resetAI();clearPendingView();resetNorbert();clearTimeout(autosaveTimer);$("login-screen").hidden=false;$("studio").hidden=true;}
function showStudio(){ clearPendingView();$("login-screen").hidden=true;$("studio").hidden=false;$("account-email").textContent=session.email;$("account-role").textContent=session.role==="owner"?"Studio owner":"Author";resetNorbert();resetAI();loadAI();setNorbertVisible(readPreference("pbr.norbert.visible",window.matchMedia("(min-width:1200px)").matches),false);showView("vault");loadProjects();}
function showView(next){
 if(next!=="vault"&&!book)return;
 rememberEditorPosition();if(view==="reader"&&next!=="reader")stopSpeech(false);
 view=next;document.querySelectorAll(".view").forEach(el=>el.hidden=el.id!=="view-"+next);
 document.querySelectorAll(".nav").forEach(el=>{const selected=el.dataset.view===next;el.classList.toggle("active",selected);if(selected)el.setAttribute("aria-current","page");else el.removeAttribute("aria-current");});
 $("breadcrumb").textContent=names[next];
 if(next==="history")loadRevisions(); if(next==="dialogue"){clearBulk();comparison=null;$("before-dialogue").value=$("manuscript").value;$("after-dialogue").value="";$("dialogue-apply").disabled=true;}
 if(next==="format")drawLayout();
 if(next==="editor")syncEditorUI();
 if(next==="reader")openReading();
}
function clearPendingView(){pendingView=null;pendingFind=false;navEpoch++;$("book-picker-notice").hidden=true;}
function showPicker(next,find=false){
 pendingView=next;pendingFind=find;
 $("book-picker-heading").textContent="Choose a book for "+names[next];
 $("book-picker-message").textContent="Open an existing book below, upload your manuscript, or try the practice book. We'll take you straight to "+names[next]+".";
 $("book-picker-notice").hidden=false;
}
async function requestView(next,find=false){
 if(next==="vault"){clearPendingView();showView("vault");return loadProjects();}
 if(book){
   clearPendingView();showView(next);
   if(find){$("find-bar").hidden=false;$("find-text").focus();}
   return true;
 }
 const epoch=++navEpoch;
 showView("vault");showPicker(next,find);
 const list=await loadProjects();
 if(epoch!==navEpoch||!session||book||!list)return false;
 if(list.length===1&&!openingBook){
   return openProject(list[0].id,next,find,epoch);
 }
 // Don't pick a manuscript on someone's behalf if there are several.
 return false;
}
function updateBookState(){
 document.querySelectorAll(".needs-book").forEach(el=>el.disabled=!book);
 if(!book){$("active-book").hidden=true;status("");return;}
 const text=$("manuscript").value;$("book-heading").textContent=$("book-title").value||"Untitled";$("active-book").textContent=$("book-title").value||"Untitled";$("active-book").hidden=false;
 $("words").textContent=(text.trim()?text.trim().split(/\s+/u).length:0).toLocaleString()+" words";
 $("chapters").textContent=text.split("\n").filter(s=>/^\s*chapter\s+(?:\d+|[ivxlcdm]+|one|two|three|four|five|six|seven|eight|nine|ten)\b/i.test(s)).length+" detected chapters";
 $("revision-label").textContent="Version "+book.revision;refreshChapters();
}
function displayBook(data){
 resetPages();resetFeatureBook(data);book=data;dirty=false;conflict=false;comparison=null;$("bulk-operation").value="dialogue";
 $("book-title").value=book.title;$("manuscript").value=book.body;$("author").value=book.settings.author;
 setLayoutFields(book.settings);$("font_size").value=book.settings.font_size;$("line_spacing").value=book.settings.line_spacing;
 runningFields.forEach(k=>$(k).value=book.settings[k]??(k.endsWith("_align")?"center":""));
 checks.forEach(k=>$(k).checked=book.settings[k]);updateBookState();status("Saved · v"+book.revision);clearPreview();drawLayout();
}
function setLayoutFields(s){const factor=units==="cm"?2.54:1;fields.forEach(k=>$(k).value=Number((s[k]*factor).toFixed(4)));
 $("trim").value=["6,9","5,8","5.5,8.5","8.5,11","9,6"].includes(s.width+","+s.height)?s.width+","+s.height:"custom";}
function readLayout(){const f=units==="cm"?2.54:1;const s={author:$("author").value,font_size:Number($("font_size").value),line_spacing:Number($("line_spacing").value)};
 fields.forEach(k=>s[k]=Math.round(Number($(k).value)/f*10000)/10000);checks.forEach(k=>s[k]=$(k).checked);runningFields.forEach(k=>s[k]=$(k).value);return s;}

function resetPages(){
 pageRequest++;pageEnds=[];pageIndex=0;pageMappedBody=null;pageMappedLayout=null;pageStale=false;pageLoading=false;editorMode="page";
 $("page-editor").value="";$("page-editor").disabled=true;
}
function pageStart(i=pageIndex){return i? pageEnds[i-1]:0;}
function mapIsCurrent(){return pageEnds.length>0&&pageMappedBody===$("manuscript").value&&pageMappedLayout===JSON.stringify(readLayout());}
function paintPageControls(){
 const ready=mapIsCurrent()&&!pageLoading;
 $("page-editor").disabled=!ready;
 $("page-prev").disabled=!ready||pageIndex===0;
 $("page-next").disabled=!ready||pageIndex>=pageEnds.length-1;
 $("page-go").disabled=!ready;$("page-number").disabled=!ready;
 $("page-refresh").disabled=pageLoading;
 $("page-number").value=ready?pageIndex+1:1;
 $("page-number").max=ready?pageEnds.length:1;
 $("page-total").textContent=ready?"of "+pageEnds.length:"of …";
 $("page-paper-label").textContent=ready?"Working page "+(pageIndex+1):"Working page";
 $("page-paper-number").textContent=ready?String(pageIndex+1):"";
 $("page-paper-header").textContent=$("header_text").value;$("page-paper-header").dataset.align=$("header_align").value;
 $("page-paper-footer").textContent=$("footer_text").value;$("page-paper-footer").dataset.align=$("footer_align").value;
 $("find-scope").textContent=editorMode==="page"?"Current page only":"Whole manuscript";
 $("replace-all").textContent=editorMode==="page"?"Replace all on page":"Replace all in book";
 ["find-next","replace-one","replace-all","find-review"].forEach(id=>$(id).disabled=editorMode==="page"&&!ready);
 if(ready)$("page-note").textContent=pageStale
  ?"Page breaks stay fixed while you edit. Refresh page breaks to recalculate them."
  :"Working pages follow your page layout. Generated contents and final PDF or Word pagination may differ.";
}
function showPage(i){
 if(!mapIsCurrent()||pageLoading)return;
 pageIndex=Math.max(0,Math.min(pageEnds.length-1,i));
 $("page-editor").value=$("manuscript").value.slice(pageStart(),pageEnds[pageIndex]);
 $("page-editor").scrollTop=0;$("page-editor").setSelectionRange(0,0);
 $("find-result").textContent="";paintPageControls();
}
async function calculatePages(anchor=0){
 if(!book||editorMode!=="page")return;
 const token=++pageRequest,id=book.id,account=session,body=$("manuscript").value,settings=readLayout(),key=JSON.stringify(settings);
 pageLoading=true;$("page-editor").value="";$("page-note").textContent="Calculating working pages…";paintPageControls();
 try{
  const result=await json("/api/projects/"+id+"/working-pages",{method:"POST",body:JSON.stringify({body,settings})});
  if(token!==pageRequest||!book||book.id!==id||session!==account||editorMode!=="page")return;
  if(body!==$("manuscript").value||key!==JSON.stringify(readLayout())){pageLoading=false;return calculatePages(anchor);}
  const ends=result.ends;
  if(!Array.isArray(ends)||!ends.length||ends.at(-1)!==body.length||ends.some((n,i)=>!Number.isInteger(n)||n<0||n>body.length||(i&&n<=ends[i-1]))){
   throw new Error("Unexpected page layout. Use Full manuscript and retry.");
  }
  pageEnds=ends;pageMappedBody=body;pageMappedLayout=key;pageStale=false;pageLoading=false;
  let index=ends.findIndex(end=>end>anchor);if(index<0)index=ends.length-1;showPage(index);
 }catch(e){
  if(token!==pageRequest)return;
  pageLoading=false;pageMappedBody=null;paintPageControls();$("page-note").textContent=e.message+" You can still edit Full manuscript or refresh page breaks.";
 }
}
function syncEditorUI(anchor=null){
 const page=editorMode==="page",rich=editorMode==="rich";
 $("mode-pages").setAttribute("aria-pressed",String(page));
 $("mode-full").setAttribute("aria-pressed",String(editorMode==="full"));
 $("mode-rich").setAttribute("aria-pressed",String(rich));
 ["page-controls","page-note","page-paper"].forEach(id=>$(id).hidden=!page);
 $("manuscript").hidden=editorMode!=="full";
 $("rich-panel").hidden=!rich;
 if(rich){$("find-bar").hidden=true;renderRich();}
 paintPageControls();
 if(page){
   if(mapIsCurrent())showPage(pageIndex);
   else if(!pageLoading)calculatePages(anchor??Math.min(pageStart(),$("manuscript").value.length));
 }
}
function setEditorMode(mode){
 if(!book||mode===editorMode)return;
 rememberEditorPosition();const anchor=manuscriptCursor;
 if(editorMode==="rich")commitRich();
 if(mode==="full"||mode==="rich"){
  pageRequest++;pageLoading=false;editorMode=mode;syncEditorUI();
  if(mode==="full"){$("manuscript").focus();$("manuscript").setSelectionRange(anchor,anchor);}
  else $("rich-editor").focus();
 }else{
  editorMode="page";syncEditorUI(anchor);
  if(mapIsCurrent()){let i=pageEnds.findIndex(end=>end>anchor);showPage(i<0?pageEnds.length-1:i);}
 }
 $("find-result").textContent="";
}
function applyPageInput(){
 if(editorMode!=="page"||!mapIsCurrent()||pageLoading)return false;
 const whole=$("manuscript"),start=pageStart(),end=pageEnds[pageIndex],text=$("page-editor").value;
 const updated=whole.value.slice(0,start)+text+whole.value.slice(end),delta=text.length-(end-start);
 if(updated===whole.value)return true;
 if(updated.length>2_000_000){$("page-editor").value=whole.value.slice(start,end);toast("The manuscript cannot exceed 2 million characters.",true);return false;}
 whole.value=updated;
 for(let i=pageIndex;i<pageEnds.length;i++)pageEnds[i]+=delta;
 pageMappedBody=whole.value;pageStale=true;
 markDirty();paintPageControls();return true;
}
function activeEditor(){return editorMode==="page"?$("page-editor"):$("manuscript");}
function commitEditor(){if(editorMode==="page")return applyPageInput();markDirty();return true;}
function drawLayout(){if(!book)return;let s=readLayout();const pages=$("layout-spread").children;
 if(!(s.width>0&&s.height>0))return;
 for(let i=0;i<2;i++){let left=(i===0&&s.mirror?s.outside:s.inside),right=(i===0&&s.mirror?s.inside:s.outside),p=pages[i];
 p.style.aspectRatio=s.width+"/"+s.height;p.style.padding=`${Math.min(40,s.top/s.height*100)}% ${Math.min(40,right/s.width*100)}% ${Math.min(40,s.bottom/s.height*100)}% ${Math.min(40,left/s.width*100)}%`;p.querySelector("span").hidden=!s.numbers;}
 $("layout-summary").textContent=`${$("width").value} × ${$("height").value} ${units} · ${s.mirror?"Mirrored":"Fixed left/right"} margins`;}
function markDirty(){if(!book)return;syncFormattingToBody();dirty=true;changeCounter++;updateBookState();status(conflict?"Conflict — copy your changes":"Unsaved changes",conflict);clearTimeout(autosaveTimer);if(!conflict)autosaveTimer=setTimeout(()=>saveBook(true),1800);}
async function saveBook(quiet=false){
 if(!book)return true;if(conflict){if(!quiet)toast("A different session saved this book. Copy your changes before reloading.",true);return false;}
 if(saving){if(quiet)return false;for(let i=0;i<40&&saving;i++)await new Promise(r=>setTimeout(r,100));if(saving){toast("Still saving. Try again in a moment.",true);return false;}}
 if(!dirty)return true;clearTimeout(autosaveTimer);saving=true;const counter=changeCounter,id=book.id;status("Saving…");
 try{const data=await json("/api/projects/"+id,{method:"PUT",body:JSON.stringify({title:$("book-title").value,body:$("manuscript").value,settings:readLayout(),revision:book.revision,marks:richMarks})});
 if(book&&book.id===id){book=data;dirty=counter!==changeCounter;updateBookState();status(dirty?"Unsaved changes":"Saved · v"+data.revision);if(view==="history")loadRevisions();}
 if(dirty)autosaveTimer=setTimeout(()=>saveBook(true),500);
 return !dirty;
 }catch(e){status(e.status===409?"Conflict — copy your changes":e.status===422?"Check book text or page settings":"Not saved",true);if(e.status===409)conflict=true;if(!quiet||e.status===409||e.status===401)toast(e.message,true);return false;}finally{saving=false;}
}
async function safeSwitch(){if(!dirty&&!saving)return true;if(await saveBook(false))return true;return confirm("Changes could not be saved. Leave this book and discard the unsaved browser edits?");}
async function openProject(id,destination=pendingView||"editor",find=pendingFind,expectedEpoch=null){
 if(openingBook)return false;
 openingBook=true;const account=session;
 try{
  if(!await safeSwitch())return false;
  const data=await json("/api/projects/"+id);
  if(session!==account||!session)return false;
  if(expectedEpoch!==null&&expectedEpoch!==navEpoch){
    if(pendingView){destination=pendingView;find=pendingFind;}else return false;
  }
  displayBook(data);clearPendingView();showView(destination);
  if(find&&destination==="editor"){$("find-bar").hidden=false;$("find-text").focus();}
  return true;
 }catch(e){toast(e.message,true);return false;}finally{openingBook=false;}
}
async function loadProjects(){const account=session;try{const list=await json("/api/projects");if(!session||session!==account)return null;$("project-count").textContent=list.length+" "+(list.length===1?"book":"books");const grid=$("projects");grid.replaceChildren();
 if(!list.length){const p=document.createElement("div");p.className="empty";const h=document.createElement("h2");h.textContent="Your bookshelf is empty.";const t=document.createElement("p");t.className="muted";t.textContent="Upload the book you have already written, or try the practice manuscript.";p.append(h,t);grid.append(p);}
 list.forEach(p=>{const btn=document.createElement("button");btn.className="project-card";const kind=document.createElement("span");kind.className="file-type";kind.textContent=p.original_name.split(".").pop()+" manuscript";const title=document.createElement("strong");title.textContent=p.title;const meta=document.createElement("small");meta.textContent="Version "+p.revision+" · "+new Date(p.updated*1000).toLocaleDateString();const owner=document.createElement("small");owner.textContent=session.role==="owner"?p.owner:"Private book";const open=document.createElement("span");open.className="open-arrow";open.textContent="Open book →";btn.append(kind,title,meta,owner,open);btn.addEventListener("click",()=>openProject(p.id));grid.append(btn);});return list;
 }catch(e){toast(e.message,true);return null;}}
async function createBook(url,options){if(!await safeSwitch())return;try{$("upload-button").disabled=true;$("sample-button").disabled=true;toast("Opening your manuscript…");let data=await json(url,options);displayBook(await json("/api/projects/"+data.id));const destination=pendingView||"editor",find=pendingFind;clearPendingView();showView(destination);if(find&&destination==="editor"){$("find-bar").hidden=false;$("find-text").focus();}if(data.warnings?.length)toast(data.warnings.join("\n"));else toast("Your book is open. The original is kept safe.");}catch(e){toast(e.message,true);}finally{$("upload-button").disabled=false;$("sample-button").disabled=false;}}
async function loadRevisions(){if(!book)return;const id=book.id;try{const rows=await json("/api/projects/"+id+"/revisions");if(!book||book.id!==id)return;const panel=$("revisions");panel.replaceChildren();if(!rows.length){panel.textContent="No previous versions yet. Your first edits will create a backup.";return;}
 rows.forEach(row=>{const line=document.createElement("div");line.className="revision-row";const desc=document.createElement("div");const h=document.createElement("strong");h.textContent="Version "+row.revision+" — "+row.title;const p=document.createElement("div");p.className="fine";p.textContent=new Date(row.saved*1000).toLocaleString();desc.append(h,p);const b=document.createElement("button");b.className="outline";b.textContent="Restore";b.onclick=async()=>{if(!confirm("Restore version "+row.revision+" as a new draft?"))return;if(!await saveBook())return;try{displayBook(await json("/api/projects/"+id+"/restore/"+row.revision,{method:"POST",body:JSON.stringify({revision:book.revision})}));await loadRevisions();toast("Revision restored.");}catch(e){toast(e.message,true);}};line.append(desc,b);panel.append(line);});
 }catch(e){toast(e.message,true);}}
function clearPreview(){if(previewUrl){URL.revokeObjectURL(previewUrl);previewUrl=null;}$("pdf-preview").removeAttribute("src");$("pdf-preview").hidden=true;$("preview-placeholder").hidden=false;}
async function preview(){if(!book||!await saveBook())return;const id=book.id;$("refresh-preview").disabled=true;try{status("Generating preview…");const r=await api("/api/projects/"+id+"/export/pdf?preview=true");const blob=await r.blob();if(!book||book.id!==id)return;clearPreview();previewUrl=URL.createObjectURL(blob);$("pdf-preview").src=previewUrl;$("pdf-preview").hidden=false;$("preview-placeholder").hidden=true;status("Saved · v"+book.revision);}catch(e){status("Preview failed",true);toast(e.message,true);}finally{$("refresh-preview").disabled=false;}}
async function download(kind){if(!book||!await saveBook())return;try{const r=await api("/api/projects/"+book.id+"/export/"+kind);const url=URL.createObjectURL(await r.blob());const a=document.createElement("a");a.href=url;a.download=(book.title||"book").replace(/[\\/:*?"<>|]/g,"_")+" - formatted."+kind;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),15000);toast("Your "+kind.toUpperCase()+" copy is ready.");}catch(e){toast(e.message,true);}}
function findNext(replace=false){const q=$("find-text").value,e=activeEditor();if(e.disabled)return;if(!q){$("find-result").textContent="Enter text to find.";return;}let start=e.value.indexOf(q,e.selectionEnd);if(start<0)start=e.value.indexOf(q);if(start<0){$("find-result").textContent="No matches.";return;}if(replace){e.setRangeText($("replace-text").value,start,start+q.length,"end");if(!commitEditor())return;$("find-result").textContent="One occurrence replaced.";}else{e.focus();e.setSelectionRange(start,start+q.length);$("find-result").textContent="Match selected.";}}
function separate(text){return text.split("\n").flatMap(line=>{const matches=[...line.matchAll(/“[^”\n]+”|"[^"\n]+"/g)];if(!matches.length)return [line];let parts=[],pos=0;matches.forEach(m=>{let before=line.slice(pos,m.index).trim();if(before)parts.push(before);parts.push(m[0]);pos=m.index+m[0].length;});let after=line.slice(pos).trim();if(after)parts.push(after);return parts;}).join("\n");}
$("login-form").addEventListener("submit",async e=>{e.preventDefault();$("login-error").textContent="";const fd=new FormData(e.target),btn=e.target.querySelector("button");btn.disabled=true;try{session=await json("/api/login",{method:"POST",body:JSON.stringify({email:fd.get("email"),password:fd.get("password")})});e.target.reset();showStudio();}catch(err){$("login-error").textContent=err.message;}finally{btn.disabled=false;}});
$("logout").onclick=async()=>{if(!await safeSwitch())return;try{await json("/api/logout",{method:"POST"});session=null;book=null;dirty=false;comparison=null;["manuscript","book-title","author","before-dialogue","after-dialogue","find-text","replace-text"].forEach(id=>$(id).value="");$("projects").replaceChildren();$("revisions").replaceChildren();$("book-heading").textContent="Your book";updateBookState();clearPreview();showLogin();}catch(e){toast(e.message,true);}};

$("book-picker-cancel").onclick=clearPendingView;
document.querySelectorAll(".nav").forEach(b=>b.onclick=()=>requestView(b.dataset.view));
$("save-now").onclick=()=>saveBook();
$("upload-button").onclick=()=>$("file-input").click();
$("file-input").onchange=()=>{const file=$("file-input").files[0];if(file){if(file.size>uploadMax){toast("Choose a file up to "+Math.floor(uploadMax/(1024*1024))+" MB.",true);}else{const form=new FormData();form.append("file",file);createBook("/api/projects/upload",{method:"POST",body:form});}}$("file-input").value="";};
$("sample-button").onclick=()=>createBook("/api/projects/sample",{method:"POST"});
["book-title","manuscript","author","font_size","line_spacing",...fields,...checks,...runningFields].forEach(k=>$(k).addEventListener("input",()=>{markDirty();if(view==="format")drawLayout();}));
$("units").onchange=()=>{let s=readLayout();units=$("units").value;setLayoutFields(s);drawLayout();};
$("trim").onchange=()=>{if($("trim").value==="custom")return;const [w,h]=$("trim").value.split(",").map(Number);const factor=units==="cm"?2.54:1;$("width").value=Number((w*factor).toFixed(4));$("height").value=Number((h*factor).toFixed(4));markDirty();drawLayout();};
$("apply-format").onclick=async()=>{if(await saveBook()){showView("export");preview();}};
$("original-download").onclick=()=>{if(book)location.href="/api/projects/"+book.id+"/original";};
$("mode-pages").onclick=()=>setEditorMode("page");
$("mode-full").onclick=()=>setEditorMode("full");
$("page-editor").addEventListener("input",applyPageInput);
$("page-prev").onclick=()=>showPage(pageIndex-1);
$("page-next").onclick=()=>showPage(pageIndex+1);
$("page-refresh").onclick=()=>calculatePages(Math.min(pageStart(),$("manuscript").value.length));
$("page-go-form").onsubmit=e=>{e.preventDefault();const n=Number($("page-number").value);if(Number.isInteger(n)&&n>=1&&n<=pageEnds.length)showPage(n-1);};
function openFind(){if(!book||view!=="editor")return;if(editorMode==="rich")setEditorMode("full");$("find-bar").hidden=false;$("find-text").focus();paintPageControls();}
$("find-open").onclick=openFind;
document.addEventListener("keydown",e=>{
 if(!(e.ctrlKey||e.metaKey)||e.altKey||!book)return;
 if(e.key.toLowerCase()==="s"){e.preventDefault();saveBook();return;}
 if(e.key.toLowerCase()==="f"||e.key.toLowerCase()==="h"){
  e.preventDefault();if(view!=="editor"){showView("editor");if(editorMode!=="full")setEditorMode("full");}openFind();
 }
});
$("find-close").onclick=()=>$("find-bar").hidden=true;
$("find-next").onclick=()=>findNext(false);
$("replace-one").onclick=()=>findNext(true);
$("replace-all").onclick=()=>{
 const q=$("find-text").value,e=activeEditor();if(!q||e.disabled)return;
 const matches=[];let at=0;const offset=editorMode==="page"?pageStart():0;
 while((at=e.value.indexOf(q,at))!==-1){matches.push({start:offset+at,end:offset+at+q.length,replacement:$("replace-text").value});at+=q.length;}
 if(!matches.length){$("find-result").textContent="No matches.";return;}
 const scope=editorMode==="page"?"on this page":"in the whole manuscript";
 if(confirm("Replace all "+matches.length+" exact matches "+scope+"?")){
  const page=editorMode==="page",oldLength=$("manuscript").value.length;
  if(applyTextEdits(matches)){
   if(page){const delta=$("manuscript").value.length-oldLength;for(let i=pageIndex;i<pageEnds.length;i++)pageEnds[i]+=delta;pageMappedBody=$("manuscript").value;pageStale=true;showPage(pageIndex);}
   $("find-result").textContent=matches.length+" replacements made.";
  }
 }
};
$("refresh-preview").onclick=preview;["pdf","docx","txt"].forEach(k=>$("download-"+k).onclick=()=>download(k));
$("delete-book").onclick=async()=>{if(!book||!confirm("Permanently remove this book from the studio, including its original upload and draft backups?"))return;try{await json("/api/projects/"+book.id,{method:"DELETE"});clearTimeout(autosaveTimer);book=null;dirty=false;resetPages();resetFeatureBook(null);clearPendingView();clearPreview();updateBookState();showView("vault");loadProjects();toast("Book removed.");}catch(e){toast(e.message,true);}};
window.addEventListener("beforeunload",e=>{if(dirty||saving){e.preventDefault();e.returnValue="";}});

function readPreference(key,fallback){try{const value=localStorage.getItem(key);return value===null?fallback:value==="true";}catch{return fallback;}}
function writePreference(key,value){try{localStorage.setItem(key,String(value));}catch{}}
function setNorbertVisible(visible,persist=true){
 $("norbert-panel").hidden=!visible;$("studio").classList.toggle("norbert-open",visible);
 $("norbert-toggle").setAttribute("aria-expanded",String(visible));
 if(persist)writePreference("pbr.norbert.visible",visible);
}
function setNorbertMotion(enabled){
 $("norbert-motion").checked=enabled;$("norbert-panel").classList.toggle("motion-off",!enabled);
}
function norbertMessage(text,author="Norbert",task=null){
 const chat=$("norbert-chat"),bubble=document.createElement("div");
 bubble.className="norbert-message"+(author==="You"?" from-user":"");
 const name=document.createElement("strong");name.textContent=author;const message=document.createElement("p");message.textContent=text;
 bubble.append(name,message);
 if(task){const action=document.createElement("button");action.className="outline small";action.textContent=task.label;action.onclick=()=>{
   Promise.resolve(requestView(task.view,task.find)).then(()=>{
    if(!book||view!==task.view)return;
    if(task.operation){$("bulk-operation").value=task.operation;$("bulk-scope").value="all";$("bulk-exact").hidden=task.operation!=="exact";runBulkPreview();}
    if(task.replace){$("bulk-operation").value="exact";$("bulk-scope").value="all";$("bulk-find").value=task.replace[0];$("bulk-replace").value=task.replace[1];$("bulk-exact").hidden=false;runBulkPreview();}
    if(task.speech){$("speech-panel").scrollIntoView({block:"start"});}
    if(task.find&&task.full){setEditorMode("full");openFind();}
   });
   if(window.matchMedia("(max-width:1199px)").matches)setNorbertVisible(false,false);
 };bubble.append(action);}
 chat.append(bubble);while(chat.children.length>20)chat.firstElementChild.remove();chat.scrollTop=chat.scrollHeight;
}
function setNorbertSkin(skin,persist=true){
 const chosen=skin==="classic"?"classic":"frat";$("norbert-skin").value=chosen;
 $("norbert-image").src=chosen==="frat"?"/static/assets/norbert-frat.png":"/static/assets/norbert.png";
 $("norbert-image").alt=chosen==="frat"?"Norbert wearing his collegiate outfit, with glasses, a golden quill and scroll":"Norbert the scholarly raven, wearing glasses and holding a golden quill and scroll";
 if(persist){try{localStorage.setItem("pbr.norbert.skin",chosen);}catch{}}
}
function resetNorbert(){
 let skin="frat";try{skin=localStorage.getItem("pbr.norbert.skin")||"frat";}catch{}
 setNorbertSkin(skin,false);
 $("norbert-chat").replaceChildren();$("norbert-question").value="";setNorbertMotion(readPreference("pbr.norbert.motion",true));
 norbertMessage("Hello, I'm Norbert. I can help you get your finished manuscript ready for publication. What would you like to do?");
}
async function answerNorbert(question){
 const q=question.toLowerCase();
 const aiPrompt=question.match(/^\s*(?:ask ai|ai)\s*:\s*(.*)$/is);
 if(aiPrompt){
  if(!aiPrompt[1].trim()){norbertMessage("Type your question after AI:.");return;}
  if(!await askAI(aiPrompt[1].trim()))norbertMessage(aiBusy?"I am still answering the previous question.":"Optional AI is not enabled. Turn it on in this panel if the server has been configured. I can still help with built-in editing tools.");
  return;
 }
 if(/^\s*(?:delete|erase|remove)\s+(?:(?:my|this|the)\s+)?(?:book|manuscript|project)\s*[.!]?\s*$/.test(q)){
  norbertMessage("To remove a book, open Draft history and use Delete this book. Download a copy first: deletion is permanent.");return;}
 if(/\b(word count|how many words|statistics|book stats|chapter count|how many chapters)\b/.test(q)){
  if(!book){norbertMessage("Open your book first and I'll be able to report its word and chapter counts.","Norbert",{view:"vault",label:"Go to My books"});return;}
  updateBookState();norbertMessage("The current manuscript has "+$("words").textContent+" and "+$("chapters").textContent+". Chapter detection looks for headings starting with Chapter and a number or common chapter label.");return;}
 const replacement=question.match(/^\s*replace\s+["“]([\s\S]+?)["”]\s+with\s+["“]([\s\S]*?)["”]\s*[.!]?\s*$/i);
 if(replacement&&replacement[1]){
  if(!book){norbertMessage("Open a book first, then ask me again to prepare the replacement.","Norbert",{view:"vault",label:"Go to My books"});return;}
  const count=$("manuscript").value.split(replacement[1]).length-1;
  norbertMessage("I found "+count+" exact matches in your manuscript. I can prepare a list of matches. Check the replacements you want, then apply them.","Norbert",{view:"dialogue",label:"Review bulk replacement",replace:[replacement[1],replacement[2]]});return;
 }
 if(/\b(chapter|chapters|headings?)\b/.test(q)&&/\b(space|spacing|blank line|line break)\b/.test(q)&&/\b(after|following)\b/.test(q)){
  if(!book){norbertMessage("Open a book first, then ask me again to prepare chapter spacing.","Norbert",{view:"vault",label:"Go to My books"});return;}
  norbertMessage("I'll interpret that as exactly one blank line after each detected chapter heading. I can prepare a before-and-after preview, without changing anything until you approve.","Norbert",{view:"dialogue",label:"Review chapter spacing",operation:"chapter-space"});return;
 }
 if(/\b(read aloud|read (?:my|the) book|listen|narrat(?:e|ion)|reading view|facing pages|two[- ]page)\b/.test(q)){
  norbertMessage("I can open the actual print-proof reader, where you can choose one or two pages and play the manuscript with a local browser voice.","Norbert",{view:"reader",label:"Read with Norbert",speech:true});return;
 }
 if(/\b(grammar|proofread|proofreading)\b/.test(q)){
  norbertMessage("I'll scan for possible repeated words, a/an agreement, lowercase I, and spaces before punctuation. These are English suggestions, not guaranteed corrections; choose which to apply.","Norbert",{view:"dialogue",label:"Review grammar suggestions",operation:"grammar"});return;
 }
 if(/\b(double spaces?|extra spaces?|multiple spaces?)\b/.test(q)){
  norbertMessage("I can find repeated spaces between words without changing indentation. Review each suggestion first.","Norbert",{view:"dialogue",label:"Review spacing",operation:"spaces"});return;
 }
 if(/\b(trailing spaces?|trailing whitespace)\b/.test(q)){
  norbertMessage("I can find trailing whitespace at the end of lines. Review each suggested removal.","Norbert",{view:"dialogue",label:"Review trailing spaces",operation:"trailing"});return;
 }
 if(/\b(blank lines?|empty lines?)\b/.test(q)&&/\b(extra|excess|remove|reduce|multiple)\b/.test(q)){
  norbertMessage("I can reduce runs of excessive blank lines to one. Review the proposed changes.","Norbert",{view:"dialogue",label:"Review blank lines",operation:"blank-lines"});return;
 }
 if(/\b(bold|italic|italics|underline|rich text)\b/.test(q)){
  norbertMessage("Open Manuscript, choose Rich text, select the words, then click Bold, Italic, or Underline. Those basic styles are saved and exported.","Norbert",{view:"editor",label:"Open manuscript"});return;
 }
 if(/\b(mass edits?|bulk edits?)\b/.test(q)){
  norbertMessage('I can prepare chapter spacing, separate dialogue quotes, or exact replacements. Try “make one space after each chapter” or replace "old text" with "new text". Review the preview before applying changes.',"Norbert",{view:"dialogue",label:"Open mass edits"});return;
 }
 if(/\b(edit|editing|go to|jump to|open)\b/.test(q)&&/\b(page|pages)\b/.test(q)){
  norbertMessage("Choose Page by page in Manuscript, then use Previous, Next, or Go to page. Changes are saved in your full manuscript. Working pages exclude generated contents.","Norbert",{view:"editor",label:"Open manuscript"});return;
 }
 if(/\b(dialogue|dialog|quotation|quotes|quote|speech)\b/.test(q)){
  norbertMessage("Use Dialogue & bulk edits, choose Separate dialogue quotations, then select Preview changes. Compare Before and After to check quotation placement and dialogue tags. Apply only if you're satisfied.","Norbert",{view:"dialogue",label:"Preview dialogue edits",operation:"dialogue"});return;}
 if(/\b(margins?|layout|trim|page size|page numbers?|numbering|contents|toc|chapter breaks?|font|spacing|inches|centimeters)\b/.test(q)){
  norbertMessage("Open Page layout to set the book size, inside and outside margins, top and bottom margins, and page numbering. You can also enable a table of contents based on chapter headings. Choose Save layout & preview when ready.","Norbert",{view:"format",label:"Open page layout"});return;}
 if(/\b(find|replace|bulk|search)\b/.test(q)){
  norbertMessage("Use Ctrl+H or Find & replace in Manuscript. Page by page searches the current page; Full manuscript searches the entire book. Replace all asks for confirmation.","Norbert",{view:"editor",find:true,label:"Open find & replace"});return;}
 if(/\b(save|saving|autosave|backups?|drafts?|revisions?|versions?|restore)\b/.test(q)){
  norbertMessage("Your edits save automatically after a short pause. You can also choose Save my work. Draft history keeps the three most recent previous saves; restoring a draft creates a new version. Check the save status before closing.","Norbert",{view:"history",label:"Open draft history"});return;}
 if(/\b(pdf|word|docx|export|download|preview|print|convert|publishing)\b/.test(q)){
  norbertMessage("Open Preview & export to generate the PDF, then download PDF, Word or plain text. Review the result before publishing. Word may paginate differently; refresh its page fields and table of contents.","Norbert",{view:"export",label:"Open preview & export"});return;}
 if(/\b(upload|import|open|start|practice|library)\b/.test(q)){
  norbertMessage("From My books, choose Upload manuscript and select a Word, readable PDF or text file. Your original is retained. You can also try a practice book without using your own manuscript.","Norbert",{view:"vault",label:"Go to My books"});return;}
 if(/\b(spell|spelling|grammar|proofread|editing|edit)\b/.test(q)){
  norbertMessage("Open Manuscript to review and edit the text. The browser can highlight spelling mistakes if spelling suggestions are enabled. For basic grammar suggestions, use Check grammar. They are rule-based and require review.","Norbert",{view:"editor",label:"Open manuscript"});return;}
 if(/\b(privacy|private|secure|security|online|ai|internet)\b/.test(q)){
  norbertMessage("This development edition uses a local PBR server and private sign-in. My built-in guide stays offline. Optional AI, if enabled, calls only the configured Ollama service on the PBR server and receives typed chat, not the manuscript. Your browser's spelling service is controlled by its own settings. Public hosting is not configured in this edition.");return;}
 if(/\b(thank|thanks)\b/.test(q)){norbertMessage("You're welcome. Let me know if you need help with another publishing step.");return;}
 if(await askAI(question))return;
 norbertMessage("I can explain or prepare chapter spacing, grammar hints, extra spaces, dialogue, read aloud, find and replace, draft backups and exports. Which would you like help with?");
}
$("norbert-toggle").onclick=()=>setNorbertVisible($("norbert-panel").hidden);
$("norbert-close").onclick=()=>{setNorbertVisible(false);$("norbert-toggle").focus();};
$("norbert-skin").onchange=()=>setNorbertSkin($("norbert-skin").value);
$("norbert-motion").onchange=()=>{setNorbertMotion($("norbert-motion").checked);writePreference("pbr.norbert.motion",$("norbert-motion").checked);};
$("norbert-form").onsubmit=e=>{e.preventDefault();const q=$("norbert-question").value.trim();if(!q)return;norbertMessage(q,"You");$("norbert-question").value="";answerNorbert(q);};
document.querySelectorAll("[data-norbert-task]").forEach(button=>button.onclick=()=>{norbertMessage(button.textContent,"You");answerNorbert(button.textContent);});

initFeatures();
(async()=>{try{const settings=await json("/api/config");uploadMax=settings.upload_max;$("upload-max-mb").textContent=String(Math.floor(uploadMax/(1024*1024)));}catch{}try{session=await json("/api/session");showStudio();}catch(err){showLogin();if(err.status===503)$("login-error").textContent=err.message;}})();
