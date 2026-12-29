"use strict";
const $ = id => document.getElementById(id);
let session=null, book=null, view="vault", dirty=false, saving=false, autosaveTimer=null, toastTimer=null, changeCounter=0, conflict=false, units="in", comparison=null, previewUrl=null;
let pendingView=null, pendingFind=false, navEpoch=0, openingBook=false;
const fields=["width","height","inside","outside","top","bottom"];
const checks=["mirror","numbers","toc","chapter_break"];
const names={vault:"My books",editor:"Manuscript",format:"Page layout",dialogue:"Dialogue & bulk edits",history:"Draft history",export:"Preview & export"};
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
function showLogin(){clearPendingView();resetNorbert();clearTimeout(autosaveTimer);$("login-screen").hidden=false;$("studio").hidden=true;}
function showStudio(){ clearPendingView();$("login-screen").hidden=true;$("studio").hidden=false;$("account-email").textContent=session.email;$("account-role").textContent=session.role==="owner"?"Studio owner":"Author";resetNorbert();setNorbertVisible(readPreference("pbr.norbert.visible",window.matchMedia("(min-width:1200px)").matches),false);showView("vault");loadProjects();}
function showView(next){
 if(next!=="vault"&&!book)return;
 view=next;document.querySelectorAll(".view").forEach(el=>el.hidden=el.id!=="view-"+next);
 document.querySelectorAll(".nav").forEach(el=>{const selected=el.dataset.view===next;el.classList.toggle("active",selected);if(selected)el.setAttribute("aria-current","page");else el.removeAttribute("aria-current");});
 $("breadcrumb").textContent=names[next];
 if(next==="history")loadRevisions(); if(next==="dialogue"){comparison=null;$("before-dialogue").value=$("manuscript").value;$("after-dialogue").value="";$("dialogue-apply").disabled=true;}
 if(next==="format")drawLayout();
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
 $("revision-label").textContent="Version "+book.revision;
}
function displayBook(data){
 book=data;dirty=false;conflict=false;comparison=null;
 $("book-title").value=book.title;$("manuscript").value=book.body;$("author").value=book.settings.author;
 setLayoutFields(book.settings);$("font_size").value=book.settings.font_size;$("line_spacing").value=book.settings.line_spacing;
 checks.forEach(k=>$(k).checked=book.settings[k]);updateBookState();status("Saved · v"+book.revision);clearPreview();drawLayout();
}
function setLayoutFields(s){const factor=units==="cm"?2.54:1;fields.forEach(k=>$(k).value=Number((s[k]*factor).toFixed(4)));
 $("trim").value=["6,9","5,8","5.5,8.5","8.5,11","9,6"].includes(s.width+","+s.height)?s.width+","+s.height:"custom";}
function readLayout(){const f=units==="cm"?2.54:1;const s={author:$("author").value,font_size:Number($("font_size").value),line_spacing:Number($("line_spacing").value)};
 fields.forEach(k=>s[k]=Math.round(Number($(k).value)/f*10000)/10000);checks.forEach(k=>s[k]=$(k).checked);return s;}
function drawLayout(){if(!book)return;let s=readLayout();const pages=$("layout-spread").children;
 if(!(s.width>0&&s.height>0))return;
 for(let i=0;i<2;i++){let left=(i===0&&s.mirror?s.outside:s.inside),right=(i===0&&s.mirror?s.inside:s.outside),p=pages[i];
 p.style.aspectRatio=s.width+"/"+s.height;p.style.padding=`${Math.min(40,s.top/s.height*100)}% ${Math.min(40,right/s.width*100)}% ${Math.min(40,s.bottom/s.height*100)}% ${Math.min(40,left/s.width*100)}%`;p.querySelector("span").hidden=!s.numbers;}
 $("layout-summary").textContent=`${$("width").value} × ${$("height").value} ${units} · ${s.mirror?"Mirrored":"Fixed left/right"} margins`;}
function markDirty(){if(!book)return;dirty=true;changeCounter++;updateBookState();status(conflict?"Conflict — copy your changes":"Unsaved changes",conflict);clearTimeout(autosaveTimer);if(!conflict)autosaveTimer=setTimeout(()=>saveBook(true),1800);}
async function saveBook(quiet=false){
 if(!book)return true;if(conflict){if(!quiet)toast("A different session saved this book. Copy your changes before reloading.",true);return false;}
 if(saving){if(quiet)return false;for(let i=0;i<40&&saving;i++)await new Promise(r=>setTimeout(r,100));if(saving){toast("Still saving. Try again in a moment.",true);return false;}}
 if(!dirty)return true;clearTimeout(autosaveTimer);saving=true;const counter=changeCounter,id=book.id;status("Saving…");
 try{const data=await json("/api/projects/"+id,{method:"PUT",body:JSON.stringify({title:$("book-title").value,body:$("manuscript").value,settings:readLayout(),revision:book.revision})});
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
function findNext(replace=false){const q=$("find-text").value,e=$("manuscript");if(!q){$("find-result").textContent="Enter text to find.";return;}let start=e.value.indexOf(q,e.selectionEnd);if(start<0)start=e.value.indexOf(q);if(start<0){$("find-result").textContent="No matches.";return;}if(replace){e.setRangeText($("replace-text").value,start,start+q.length,"end");markDirty();$("find-result").textContent="One occurrence replaced.";}else{e.focus();e.setSelectionRange(start,start+q.length);$("find-result").textContent="Match selected.";}}
function separate(text){return text.split("\n").flatMap(line=>{const matches=[...line.matchAll(/“[^”\n]+”|"[^"\n]+"/g)];if(!matches.length)return [line];let parts=[],pos=0;matches.forEach(m=>{let before=line.slice(pos,m.index).trim();if(before)parts.push(before);parts.push(m[0]);pos=m.index+m[0].length;});let after=line.slice(pos).trim();if(after)parts.push(after);return parts;}).join("\n");}
$("login-form").addEventListener("submit",async e=>{e.preventDefault();$("login-error").textContent="";const fd=new FormData(e.target),btn=e.target.querySelector("button");btn.disabled=true;try{session=await json("/api/login",{method:"POST",body:JSON.stringify({email:fd.get("email"),password:fd.get("password")})});e.target.reset();showStudio();}catch(err){$("login-error").textContent=err.message;}finally{btn.disabled=false;}});
$("logout").onclick=async()=>{if(!await safeSwitch())return;try{await json("/api/logout",{method:"POST"});session=null;book=null;dirty=false;comparison=null;["manuscript","book-title","author","before-dialogue","after-dialogue","find-text","replace-text"].forEach(id=>$(id).value="");$("projects").replaceChildren();$("revisions").replaceChildren();$("book-heading").textContent="Your book";updateBookState();clearPreview();showLogin();}catch(e){toast(e.message,true);}};
$("brand-home").onclick=e=>{e.preventDefault();requestView("vault");};
$("book-picker-cancel").onclick=clearPendingView;
document.querySelectorAll(".nav").forEach(b=>b.onclick=()=>requestView(b.dataset.view));
$("save-now").onclick=()=>saveBook();
$("upload-button").onclick=()=>$("file-input").click();
$("file-input").onchange=()=>{const file=$("file-input").files[0];if(file){if(file.size>20*1024*1024){toast("Choose a file up to 20 MB.",true);}else{const form=new FormData();form.append("file",file);createBook("/api/projects/upload",{method:"POST",body:form});}}$("file-input").value="";};
$("sample-button").onclick=()=>createBook("/api/projects/sample",{method:"POST"});
["book-title","manuscript","author","font_size","line_spacing",...fields,...checks].forEach(k=>$(k).addEventListener("input",()=>{markDirty();if(view==="format")drawLayout();}));
$("units").onchange=()=>{let s=readLayout();units=$("units").value;setLayoutFields(s);drawLayout();};
$("trim").onchange=()=>{if($("trim").value==="custom")return;const [w,h]=$("trim").value.split(",").map(Number);const factor=units==="cm"?2.54:1;$("width").value=Number((w*factor).toFixed(4));$("height").value=Number((h*factor).toFixed(4));markDirty();drawLayout();};
$("apply-format").onclick=async()=>{if(await saveBook()){showView("export");preview();}};
$("original-download").onclick=()=>{if(book)location.href="/api/projects/"+book.id+"/original";};
$("find-open").onclick=()=>{$("find-bar").hidden=false;$("find-text").focus();};
$("find-close").onclick=()=>$("find-bar").hidden=true;
$("find-next").onclick=()=>findNext(false);
$("replace-one").onclick=()=>findNext(true);
$("replace-all").onclick=()=>{const q=$("find-text").value,e=$("manuscript");if(!q)return;const n=e.value.split(q).length-1;if(!n){$("find-result").textContent="No matches.";return;}if(confirm("Replace all "+n+" exact matches?")){e.value=e.value.split(q).join($("replace-text").value);markDirty();$("find-result").textContent=n+" replacements made.";}};
$("dialogue-preview").onclick=()=>{comparison={before:$("manuscript").value,after:separate($("manuscript").value)};$("before-dialogue").value=comparison.before;$("after-dialogue").value=comparison.after;$("dialogue-apply").disabled=comparison.before===comparison.after;if(comparison.before===comparison.after)toast("No complete inline quote pairs needed separating.");};
$("dialogue-apply").onclick=()=>{if(!comparison||comparison.before!==$("manuscript").value){toast("Text changed. Make a new preview.",true);return;}if(confirm("Apply the reviewed dialogue changes?")){$("manuscript").value=comparison.after;markDirty();showView("editor");comparison=null;}};
$("refresh-preview").onclick=preview;["pdf","docx","txt"].forEach(k=>$("download-"+k).onclick=()=>download(k));
$("delete-book").onclick=async()=>{if(!book||!confirm("Permanently remove this book from the studio, including its original upload and draft backups?"))return;try{await json("/api/projects/"+book.id,{method:"DELETE"});clearTimeout(autosaveTimer);book=null;dirty=false;clearPendingView();clearPreview();updateBookState();showView("vault");loadProjects();toast("Book removed.");}catch(e){toast(e.message,true);}};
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
   requestView(task.view,task.find);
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
function answerNorbert(question){
 const q=question.toLowerCase();
 if(/\b(delete|erase|remove)\b.*\b(book|manuscript|project)\b/.test(q)){
  norbertMessage("To remove a book, open Draft history and use Delete this book. Download a copy first: deletion is permanent.");return;}
 if(/\b(word count|how many words|statistics|book stats|chapter count|how many chapters)\b/.test(q)){
  if(!book){norbertMessage("Open your book first and I'll be able to report its word and chapter counts.","Norbert",{view:"vault",label:"Go to My books"});return;}
  updateBookState();norbertMessage("The current manuscript has "+$("words").textContent+" and "+$("chapters").textContent+". Chapter detection looks for headings starting with Chapter and a number or common chapter label.");return;}
 if(/\b(dialogue|dialog|quotation|quotes|quote|speech)\b/.test(q)){
  norbertMessage("Use Dialogue & bulk edits, then select Preview separation. Compare Before and After to check quotation placement and dialogue tags. Apply only if you're satisfied.","Norbert",{view:"dialogue",label:"Open dialogue tools"});return;}
 if(/\b(margins?|layout|trim|page size|page numbers?|numbering|contents|toc|chapter breaks?|font|spacing|inches|centimeters)\b/.test(q)){
  norbertMessage("Open Page layout to set the book size, inside and outside margins, top and bottom margins, and page numbering. You can also enable a table of contents based on chapter headings. Choose Save layout & preview when ready.","Norbert",{view:"format",label:"Open page layout"});return;}
 if(/\b(find|replace|bulk|search)\b/.test(q)){
  norbertMessage("Use Find & replace in Manuscript. Find next selects one exact match. Replace next changes one match, and Replace all asks for confirmation before changing all exact matches.","Norbert",{view:"editor",find:true,label:"Open find & replace"});return;}
 if(/\b(save|saving|autosave|backups?|drafts?|revisions?|versions?|restore)\b/.test(q)){
  norbertMessage("Your edits save automatically after a short pause. You can also choose Save my work. Draft history keeps the three most recent previous saves; restoring a draft creates a new version. Check the save status before closing.","Norbert",{view:"history",label:"Open draft history"});return;}
 if(/\b(pdf|word|docx|export|download|preview|print|convert|publishing)\b/.test(q)){
  norbertMessage("Open Preview & export to generate the PDF, then download PDF, Word or plain text. Review the result before publishing. Word may paginate differently; refresh its page fields and table of contents.","Norbert",{view:"export",label:"Open preview & export"});return;}
 if(/\b(upload|import|open|start|practice|library)\b/.test(q)){
  norbertMessage("From My books, choose Upload manuscript and select a Word, readable PDF or text file. Your original is retained. You can also try a practice book without using your own manuscript.","Norbert",{view:"vault",label:"Go to My books"});return;}
 if(/\b(spell|spelling|grammar|proofread|editing|edit)\b/.test(q)){
  norbertMessage("Open Manuscript to review and edit the text. The browser can highlight spelling mistakes if spelling suggestions are enabled. Full grammar checking and AI proofreading are not available in this release.","Norbert",{view:"editor",label:"Open manuscript"});return;}
 if(/\b(privacy|private|secure|security|online|ai|internet)\b/.test(q)){
  norbertMessage("This development edition uses a local PBR server and private sign-in. I am a built-in guide and do not call external AI services. Your browser's spelling service is controlled by its own settings. Public hosting is not configured in this edition.");return;}
 if(/\b(thank|thanks)\b/.test(q)){norbertMessage("You're welcome. Let me know if you need help with another publishing step.");return;}
 norbertMessage("I can explain importing a book, margins, page numbers, dialogue, find and replace, draft backups, word counts, or PDF and Word exports. Which would you like help with?");
}
$("norbert-toggle").onclick=()=>setNorbertVisible($("norbert-panel").hidden);
$("norbert-close").onclick=()=>{setNorbertVisible(false);$("norbert-toggle").focus();};
$("norbert-skin").onchange=()=>setNorbertSkin($("norbert-skin").value);
$("norbert-motion").onchange=()=>{setNorbertMotion($("norbert-motion").checked);writePreference("pbr.norbert.motion",$("norbert-motion").checked);};
$("norbert-form").onsubmit=e=>{e.preventDefault();const q=$("norbert-question").value.trim();if(!q)return;norbertMessage(q,"You");$("norbert-question").value="";answerNorbert(q);};
document.querySelectorAll("[data-norbert-task]").forEach(button=>button.onclick=()=>{norbertMessage(button.textContent,"You");answerNorbert(button.textContent);});

(async()=>{try{session=await json("/api/session");showStudio();}catch{showLogin();}})();
