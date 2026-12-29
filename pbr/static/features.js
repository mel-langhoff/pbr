"use strict";
/* Inline formats, chapter navigation, review, print proof, speech and optional chat.
   The canonical manuscript remains the existing full-text textarea. */
const MAX_FORMAT_MARKS=20000, MARK_KEYS=["bold","italic","underline"];
let richMarks=[], markedBody="", selectedSpeechText="", manuscriptCursor=0, chapterCache=null;
function sameFormat(a,b){return MARK_KEYS.every(k=>!!a[k]===!!b[k]);}
function cleanMarks(list){
 const out=[];
 for(const m of list.sort((a,b)=>a.start-b.start||a.end-b.end)){
  if(m.end<=m.start||!MARK_KEYS.some(k=>m[k]))continue;
  const n={start:m.start,end:m.end,bold:!!m.bold,italic:!!m.italic,underline:!!m.underline},last=out.at(-1);
  if(last&&last.end===n.start&&sameFormat(last,n))last.end=n.end;else out.push(n);
 }
 return out;
}
function commonChange(old,next){
 let a=0,x=old.length,y=next.length;
 while(a<x&&a<y&&old.charCodeAt(a)===next.charCodeAt(a))a++;
 if(a>0&&a<x&&old.charCodeAt(a)>=0xdc00&&old.charCodeAt(a)<=0xdfff)a--;
 while(x>a&&y>a&&old.charCodeAt(x-1)===next.charCodeAt(y-1)){x--;y--;}
 if(x<old.length&&x>0&&old.charCodeAt(x)>=0xdc00&&old.charCodeAt(x)<=0xdfff){x++;y++;}
 return {start:a,end:x,replacement:next.slice(a,y)};
}
function spliceFormats(start,end,replacementLength){
 const delta=replacementLength-(end-start),out=[];
 const source=richMarks.find(m=>m.start<=start&&start<m.end)||
   (start===end?richMarks.find(m=>m.start<start&&start===m.end):null);
 for(const m of richMarks){
  if(m.end<=start)out.push({...m});
  else if(m.start>=end)out.push({...m,start:m.start+delta,end:m.end+delta});
  else{
   if(m.start<start)out.push({...m,end:start});
   if(m.end>end)out.push({...m,start:start+replacementLength,end:m.end+delta});
  }
 }
 if(source&&replacementLength)out.push({...source,start,end:start+replacementLength});
 richMarks=cleanMarks(out);
}
function syncFormattingToBody(){
 const next=$("manuscript").value;
 if(next!==markedBody){
  const change=commonChange(markedBody,next);
  spliceFormats(change.start,change.end,change.replacement.length);
  markedBody=next;
 }
}
function resetFeatureBook(data){
 richMarks=cleanMarks((data?.marks||[]).map(m=>({...m})));markedBody=data?.body||"";
 selectedSpeechText="";manuscriptCursor=0;chapterCache=null;
 $("rich-editor").replaceChildren();clearReader();clearBulk();
}
function applyTextEdits(edits){
 // All edits refer to one unchanged source. Copy text and formatting once,
 // rather than slicing the whole manuscript for every individual suggestion.
 const source=$("manuscript").value;syncFormattingToBody();
 const ordered=[...edits].sort((a,b)=>a.start-b.start||a.end-b.end);
 let prev=0,at=0,mi=0;const parts=[],out=[];
 function copyUnchanged(a,b){
  while(mi<richMarks.length&&richMarks[mi].end<=a)mi++;
  for(let j=mi;j<richMarks.length&&richMarks[j].start<b;j++){
   const m=richMarks[j],x=Math.max(a,m.start),y=Math.min(b,m.end);
   if(y>x)out.push({...m,start:at+x-a,end:at+y-a});
  }
  parts.push(source.slice(a,b));at+=b-a;
 }
 function formatAt(start,end){
  let lo=0,hi=richMarks.length;
  while(lo<hi){const mid=(lo+hi)>>1;if(richMarks[mid].end<=start)lo=mid+1;else hi=mid;}
  const m=richMarks[lo];if(m&&m.start<=start)return m;
  const left=richMarks[lo-1];return start===end&&left?.end===start?left:null;
 }
 for(const e of ordered){
  if(e.start<prev||e.end<e.start||e.end>source.length)return false;
  copyUnchanged(prev,e.start);
  const m=formatAt(e.start,e.end);
  if(m&&e.replacement.length)out.push({...m,start:at,end:at+e.replacement.length});
  parts.push(e.replacement);at+=e.replacement.length;prev=e.end;
 }
 copyUnchanged(prev,source.length);
 if(at>2000000){toast("The manuscript cannot exceed 2 million characters.",true);return false;}
 const nextMarks=cleanMarks(out);
 if(nextMarks.length>MAX_FORMAT_MARKS){toast("Too many formatting ranges. Reduce the number of edits.",true);return false;}
 const next=parts.join("");richMarks=nextMarks;$("manuscript").value=next;markedBody=next;markDirty();return true;
}
function renderRich(){
 syncFormattingToBody();
 const body=$("manuscript").value,root=$("rich-editor"),frag=document.createDocumentFragment();
 let offset=0,mi=0;
 for(const line of body.split("\n")){
  const div=document.createElement("div");div.className="rich-line";
  const end=offset+line.length;let pos=offset;
  while(mi<richMarks.length&&richMarks[mi].end<=pos)mi++;
  let j=mi;
  while(j<richMarks.length&&richMarks[j].start<end){
   const m=richMarks[j],a=Math.max(m.start,pos),b=Math.min(m.end,end);
   if(a>pos)div.append(document.createTextNode(body.slice(pos,a)));
   if(b>a){
    let node=document.createTextNode(body.slice(a,b));
    for(const [flag,tag] of [["bold","strong"],["italic","em"],["underline","u"]]){
     if(m[flag]){const wrap=document.createElement(tag);wrap.append(node);node=wrap;}
    }
    div.append(node);pos=b;
   }
   if(m.end<=end)j++;else break;
  }
  if(pos<end)div.append(document.createTextNode(body.slice(pos,end)));
  if(!line.length)div.append(document.createElement("br"));
  frag.append(div);offset=end+1;mi=j;
 }
 root.replaceChildren(frag);
}
function readRichDOM(){
 let text="",marks=[];
 const block=new Set(["DIV","P","LI","H1","H2","H3","BLOCKQUOTE"]);
 function add(value,format){
  if(!value)return;const start=text.length;text+=value;
  if(MARK_KEYS.some(k=>format[k]))marks.push({start,end:text.length,...format});
 }
 function nodeFormat(node,format){
  const f={...format},tag=node.tagName,style=node.style;
  if(tag==="B"||tag==="STRONG")f.bold=true;
  if(tag==="I"||tag==="EM")f.italic=true;
  if(tag==="U")f.underline=true;
  if(style){
   if(style.fontWeight==="bold"||Number(style.fontWeight)>=600)f.bold=true;
   if(style.fontWeight==="normal")f.bold=false;
   if(style.fontStyle==="italic")f.italic=true;
   if(style.fontStyle==="normal")f.italic=false;
   if((style.textDecorationLine||style.textDecoration).includes("underline"))f.underline=true;
  }
  return f;
 }
 function container(node,format){
  const children=[...node.childNodes];
  if(children.length===1&&children[0].nodeName==="BR")return;
  let seen=false,previousBlock=false;
  for(let i=0;i<children.length;i++){
   const child=children[i],isBlock=child.nodeType===1&&block.has(child.tagName);
   if(seen&&(isBlock||previousBlock))add("\n",{});
   if(child.nodeType===3)add(child.nodeValue,format);
   else if(child.nodeType===1){
    if(child.tagName==="BR"){
     // Browsers append a final filler BR to contenteditable paragraphs.
     if(i!==children.length-1||children[i-1]?.nodeName==="BR")add("\n",format);
    }else container(child,nodeFormat(child,format));
   }
   seen=true;previousBlock=isBlock;
  }
 }
 container($("rich-editor"),{});
 return {text,marks:cleanMarks(marks)};
}
function commitRich(){
 if(!book||editorMode!=="rich")return;
 const result=readRichDOM();
 if(result.text.length>2000000||result.marks.length>MAX_FORMAT_MARKS){
  toast("The formatted manuscript exceeds the supported size. Last valid text is retained.",true);renderRich();return;
 }
 if(result.text===$("manuscript").value&&JSON.stringify(result.marks)===JSON.stringify(richMarks))return;
 $("manuscript").value=result.text;markedBody=result.text;richMarks=result.marks;markDirty();
}
function chapterEntries(body){
 if(chapterCache?.body===body)return chapterCache.entries;
 const out=[];let offset=0;
 for(const line of body.split("\n")){
  if(/^[ \t]*chapter[ \t]+(?:\d+|[ivxlcdm]+|one|two|three|four|five|six|seven|eight|nine|ten)\b/i.test(line))
   out.push({title:line.trim(),start:offset,end:body.length});
  offset+=line.length+1;
 }
 for(let i=0;i+1<out.length;i++)out[i].end=out[i+1].start;
 chapterCache={body,entries:out};return out;
}
function refreshChapters(){
 const items=chapterEntries($("manuscript").value),select=$("chapter-jump"),previous=select.value;
 if(select.dataset.count===String(items.length)&&select.dataset.text===items.map(x=>x.title.slice(0,200)+x.start).join("|"))return;
 select.replaceChildren(new Option(items.length?"Choose a chapter":"No chapter headings detected",""));
 for(const item of items)select.append(new Option(item.title.slice(0,180),String(item.start)));
 select.value=previous; if(select.selectedIndex<0)select.selectedIndex=0;
 select.dataset.count=String(items.length);select.dataset.text=items.map(x=>x.title.slice(0,200)+x.start).join("|");
}
function cursorOffset(){
 if(view==="editor"&&editorMode==="page"&&mapIsCurrent())return pageStart()+$("page-editor").selectionStart;
 if(view==="editor"&&editorMode==="full")return $("manuscript").selectionStart;
 return manuscriptCursor;
}
function rememberEditorPosition(){
 if(view!=="editor"||!book)return;
 if(editorMode==="page"&&mapIsCurrent()){
  manuscriptCursor=pageStart()+$("page-editor").selectionStart;
  const e=$("page-editor");if(e.selectionEnd>e.selectionStart)selectedSpeechText=e.value.slice(e.selectionStart,e.selectionEnd);
 }else if(editorMode==="full"){
  const e=$("manuscript");manuscriptCursor=e.selectionStart;
  if(e.selectionEnd>e.selectionStart)selectedSpeechText=e.value.slice(e.selectionStart,e.selectionEnd);
 }else if(editorMode==="rich"){
  const sel=window.getSelection();if(sel&&$("rich-editor").contains(sel.anchorNode)){
   if(!sel.isCollapsed)selectedSpeechText=sel.toString();
   const range=sel.getRangeAt(0).cloneRange();range.selectNodeContents($("rich-editor"));range.setEnd(sel.anchorNode,sel.anchorOffset);
   // Native Range.toString does not always include paragraph separators; use
   // closest line to map the reading/chapter scope conservatively.
   const line=sel.anchorNode.nodeType===1?sel.anchorNode.closest(".rich-line"):sel.anchorNode.parentElement?.closest(".rich-line");
   if(line){const index=Array.from($("rich-editor").children).indexOf(line);manuscriptCursor=$("manuscript").value.split("\n").slice(0,index).reduce((n,x)=>n+x.length+1,0);}
  }
 }
}
function scopeRange(scope,body){
 if(scope==="all")return {start:0,end:body.length};
 const at=Math.min(body.length,manuscriptCursor);
 if(scope==="page"){
  if(!mapIsCurrent())throw new Error("Open Page by page in Manuscript and calculate page breaks first.");
  return {start:pageStart(),end:pageEnds[pageIndex]};
 }
 if(scope==="chapter"){
  const entries=chapterEntries(body),c=entries.find(x=>x.start<=at&&at<x.end)||(at===body.length?entries.at(-1):entries[0]);
  if(!c)throw new Error("No chapter heading was detected.");return c;
 }
 return {start:0,end:body.length};
}
function jumpChapter(){
 const value=$("chapter-jump").value;if(value==="")return;
 const at=Number(value);manuscriptCursor=at;
 if(editorMode==="full"){
  const e=$("manuscript");e.focus();e.setSelectionRange(at,at);e.scrollTop=e.scrollHeight*(at/Math.max(1,e.value.length));
 }else if(editorMode==="rich"){
  const index=$("manuscript").value.slice(0,at).split("\n").length-1;
  const line=$("rich-editor").children[index];if(line){line.scrollIntoView({block:"center"});const range=document.createRange();range.selectNodeContents(line);range.collapse(true);const sel=window.getSelection();sel.removeAllRanges();sel.addRange(range);$("rich-editor").focus();}
 }else if(mapIsCurrent()){
  const i=pageEnds.findIndex(end=>end>at);showPage(i<0?pageEnds.length-1:i);
 }else calculatePages(at);
}

/* Individually reviewable mass editing. */
let bulkReview=null,bulkPage=0;const REVIEW_PAGE_SIZE=30,MAX_SUGGESTIONS=20000;
function clearBulk(){
 bulkReview=null;bulkPage=0;
 $("bulk-review").hidden=true;$("bulk-rows").replaceChildren();$("dialogue-apply").disabled=true;
}
function proposals(text,operation,find="",replace=""){
 const results=[];
 function add(start,end,replacement,reason){
  if(text.slice(start,end)===replacement)return;
  if(results.length>=MAX_SUGGESTIONS)throw new Error("Too many suggestions. Review one chapter or working page at a time.");
  results.push({start,end,replacement,reason,checked:operation!=="grammar"});
 }
 function matches(re,fn,reason){for(const m of text.matchAll(re))add(m.index,m.index+m[0].length,fn(m),reason);}
 if(operation==="dialogue"){
  let at=0;for(const line of text.split("\n")){const after=separate(line);add(at,at+line.length,after,"Put complete quotation pairs on separate lines");at+=line.length+1;}
 }else if(operation==="chapter-space"){
  const re=/^[ \t]*chapter[ \t]+(?:\d+|[ivxlcdm]+|one|two|three|four|five|six|seven|eight|nine|ten)\b[^\n]*/gim;
  for(const m of text.matchAll(re)){
   const a=m.index+m[0].length;let b=a;
   if(text[b]==="\n")b++;
   while(b<text.length){const blank=text.slice(b).match(/^[ \t]*\n/);if(!blank)break;b+=blank[0].length;}
   if(b===text.length||!text.slice(b).trim())b=text.length;
   add(a,b,"\n\n","Exactly one blank line after the heading");
  }
 }else if(operation==="spaces")matches(/(?<=\S)[ \t]{2,}(?=\S)/g,()=>" ","Multiple spaces between words");
 else if(operation==="trailing")matches(/[ \t]+(?=\n|$)/g,()=>"","Trailing whitespace");
 else if(operation==="blank-lines")matches(/\n(?:[ \t]*\n){2,}/g,()=>"\n\n","More than one consecutive blank line");
 else if(operation==="exact"){
  if(!find)throw new Error("Enter exact text to find.");
  let at=0;while((at=text.indexOf(find,at))!==-1){add(at,at+find.length,replace,"Exact text match");at+=find.length;}
 }else if(operation==="grammar"){
  // Conservative English proofreading hints, not linguistic certainty.
  matches(/\b([A-Za-z]+)[ \t]+\1\b/gi,m=>m[1],"Possible repeated word");
  matches(/\b([aA])[ \t]+([aeiou][a-z]{2,})\b/g,m=>{
   if(/^(uni|use|user|euro|ewe|one|once|ubiq|utility)/i.test(m[2]))return m[0];
   return m[1]+"n "+m[2];
  },"Possible a/an agreement");
  matches(/\b([aA]n)[ \t]+([b-df-hj-np-tv-z][a-z]{2,})\b/g,m=>{
   if(/^(honest|honor|hour|heir|herb)/i.test(m[2]))return m[0];
   return m[1][0]+" "+m[2];
  },"Possible an/a agreement");
  matches(/[ \t]+(?=[,;!?])/g,()=>"","Possible extra space before punctuation");
  matches(/\b(i)\b/g,()=>"I","Possible lowercase English pronoun");
 }
 results.sort((a,b)=>a.start-b.start||a.end-b.end);
 const unique=[];for(const item of results)if(!unique.length||item.start>=unique.at(-1).end)unique.push(item);
 return unique;
}
function selectedPreview(){
 if(!bulkReview)return;
 const selected=bulkReview.items.filter(x=>x.checked);
 let text="",pos=0;for(const item of selected){text+=bulkReview.source.slice(pos,item.start)+item.replacement;pos=item.end;}text+=bulkReview.source.slice(pos);
 $("after-dialogue").value=text;
 $("dialogue-apply").disabled=!selected.length;
 $("bulk-count").textContent=selected.length+" selected of "+bulkReview.items.length+" suggestions"+(bulkReview.operation==="grammar"?" · English rule-based suggestions may be wrong. Review each.":"");
}
function paintBulk(){
 if(!bulkReview)return;
 const root=$("bulk-rows"),items=bulkReview.items;root.replaceChildren();
 const pages=Math.max(1,Math.ceil(items.length/REVIEW_PAGE_SIZE));bulkPage=Math.min(bulkPage,pages-1);
 $("bulk-page").textContent="Review page "+(bulkPage+1)+" of "+pages;
 $("bulk-prev").disabled=bulkPage===0;$("bulk-next").disabled=bulkPage>=pages-1;
 for(const [i,item] of items.slice(bulkPage*REVIEW_PAGE_SIZE,(bulkPage+1)*REVIEW_PAGE_SIZE).entries()){
  const index=bulkPage*REVIEW_PAGE_SIZE+i;
  const row=document.createElement("div");row.className="suggestion-row";
  const check=document.createElement("input");check.type="checkbox";check.checked=item.checked;check.setAttribute("aria-label","Accept suggestion "+(index+1));
  check.onchange=()=>{item.checked=check.checked;selectedPreview();};
  const info=document.createElement("div"),reason=document.createElement("strong"),context=document.createElement("p"),before=document.createElement("pre"),afterLabel=document.createElement("label"),after=document.createElement("textarea");
  reason.textContent=(index+1)+". "+item.reason;
  context.className="fine";context.textContent=bulkReview.source.slice(Math.max(0,item.start-45),item.start)+" ⟦"+bulkReview.source.slice(item.start,Math.min(item.end,item.start+120))+"⟧ "+bulkReview.source.slice(item.end,item.end+45);
  before.className="suggestion-before";before.textContent=bulkReview.source.slice(item.start,item.end)||"(empty)";
  afterLabel.textContent="Proposed replacement";after.rows=2;after.value=item.replacement;
  after.setAttribute("aria-label","Replacement "+(index+1));
  after.oninput=()=>{item.replacement=after.value;selectedPreview();};
  afterLabel.append(after);info.append(reason,context,before,afterLabel);row.append(check,info);root.append(row);
 }
 if(!items.length){const p=document.createElement("p");p.textContent="No changes suggested.";root.append(p);}
 $("bulk-review").hidden=false;selectedPreview();
}
function runBulkPreview(explicitScope=null){
 if(!book)return;rememberEditorPosition();
 const operation=$("bulk-operation").value,source=$("manuscript").value;
 try{
  const range=explicitScope||scopeRange($("bulk-scope").value,source);
  const items=proposals(source.slice(range.start,range.end),operation,$("bulk-find").value,$("bulk-replace").value)
    .map(x=>({...x,start:x.start+range.start,end:x.end+range.start}));
  bulkReview={source,operation,items};bulkPage=0;$("before-dialogue").value=source;paintBulk();
 }catch(e){clearBulk();toast(e.message,true);}
}
function applyBulkReview(){
 if(!bulkReview||bulkReview.source!==$("manuscript").value){toast("The manuscript changed. Run the preview again.",true);return;}
 const items=bulkReview.items.filter(x=>x.checked);
 if(!items.length)return;
 if(!confirm("Apply "+items.length+" checked changes? Unchecked suggestions will not be changed."))return;
 if(applyTextEdits(items)){clearBulk();showView("editor");toast(items.length+" reviewed changes applied.");}
}
function chooseBulk(operation,scope="all"){
 if(!book)return;rememberEditorPosition();showView("dialogue");$("bulk-operation").value=operation;$("bulk-scope").value=scope;
 $("bulk-exact").hidden=operation!=="exact";runBulkPreview();
}
function reviewFindMatches(){
 const f=$("find-text").value,r=$("replace-text").value;if(!f)return toast("Enter text to find.",true);
 const range=editorMode==="page"&&mapIsCurrent()?{start:pageStart(),end:pageEnds[pageIndex]}:{start:0,end:$("manuscript").value.length};
 const scope=editorMode==="page"?"page":"all";rememberEditorPosition();showView("dialogue");$("bulk-operation").value="exact";$("bulk-scope").value=scope;
 $("bulk-find").value=f;$("bulk-replace").value=r;$("bulk-exact").hidden=false;runBulkPreview(range);
}

/* Actual generated proof pages; authorization is checked on every server image. */
let readerToken=0,readerMeta=null,readerPage=1,readerBusy=false;
function clearReader(){
 readerToken++;readerMeta=null;readerPage=1;readerBusy=false;
 $("reader-pages").replaceChildren();$("reader-status").textContent="Generate a reading proof to see the formatted pages.";readerControls();stopSpeech(false);
}
function readerControls(){
 const ready=!!readerMeta&&!readerBusy;
 $("reader-page").max=ready?readerMeta.count:1;$("reader-page").value=readerPage;
 $("reader-total").textContent=ready?"of "+readerMeta.count:"of …";
 $("reader-go").disabled=!ready;$("reader-page").disabled=!ready;
 $("reader-prev").disabled=!ready||readerPage<=1;
 const facing=$("reader-mode").value==="facing",last=facing?(readerPage===1?1:Math.floor(readerPage/2)*2+1):readerPage;
 $("reader-next").disabled=!ready||last>=readerMeta?.count;
 $("reader-refresh").disabled=readerBusy;
}
function renderReader(){
 if(!readerMeta||!book)return;
 const facing=$("reader-mode").value==="facing";
 const pages=facing?(readerPage===1?[0,1]:[Math.floor(readerPage/2)*2,Math.floor(readerPage/2)*2+1]):[readerPage];
 const container=$("reader-pages");container.replaceChildren();
 container.classList.toggle("facing",facing);container.dataset.zoom=$("reader-zoom").value;
 for(const p of pages){
  const sheet=document.createElement("figure");sheet.className="reader-sheet";
  if(p<1||p>readerMeta.count){sheet.classList.add("reader-blank");sheet.setAttribute("aria-hidden","true");}
  else{
   const img=document.createElement("img"),caption=document.createElement("figcaption");
   img.src="/api/projects/"+book.id+"/reading/page/"+p+"?revision="+readerMeta.revision;
   img.alt="Formatted PDF page "+p;img.onerror=()=>{$("reader-status").textContent="A proof page could not load. Refresh proof to try again.";};
   caption.textContent="Page "+p;sheet.append(img,caption);
  }
  container.append(sheet);
 }
 $("reader-status").textContent="Actual formatted PDF proof · "+readerMeta.count+" pages. Page 1 is on the right in two-page view.";
 readerControls();
}
async function openReading(force=false){
 if(!book||readerBusy)return;
 if(readerMeta&&readerMeta.id===book.id&&readerMeta.revision===book.revision&&!dirty&&!force){renderReader();return;}
 const token=++readerToken,id=book.id; readerBusy=true;readerControls();
 $("reader-status").textContent="Saving work and generating the reading proof…";$("reader-pages").replaceChildren();
 try{
  if(!await saveBook())throw new Error("Save the manuscript successfully before reading the formatted proof.");
  if(token!==readerToken||!book||book.id!==id)return;
  const info=await json("/api/projects/"+id+"/reading");
  if(token!==readerToken||!book||book.id!==id)return;
  readerMeta={...info,id};readerPage=Math.min(readerPage,info.count||1);readerBusy=false;renderReader();
 }catch(e){if(token===readerToken){readerBusy=false;readerMeta=null;$("reader-status").textContent=e.message;readerControls();}}
}
function readerMove(direction){
 if(!readerMeta)return;
 if($("reader-mode").value==="single")readerPage=Math.max(1,Math.min(readerMeta.count,readerPage+direction));
 else if(direction<0)readerPage=readerPage===1?1:Math.max(1,Math.floor(readerPage/2)*2-2);
 else readerPage=Math.min(readerMeta.count,readerPage===1?2:Math.floor(readerPage/2)*2+2);
 renderReader();
}

/* Read aloud uses only browser voices declaring localService=true. */
let localVoices=[],speechRun=0,speaking=false,speechPaused=false,speechUtterance=null,speechChunks=[],speechIndex=0;
function speechControls(){
 $("speech-play").disabled=!localVoices.length||speaking;$("speech-test").disabled=!localVoices.length||speaking;
 $("speech-pause").disabled=!speaking;$("speech-pause").textContent=speechPaused?"Resume":"Pause";
 $("speech-stop").disabled=!speaking;
}
function loadVoices(){
 const select=$("speech-voice"),old=select.value;
 localVoices=window.speechSynthesis?window.speechSynthesis.getVoices().filter(v=>v.localService===true):[];
 // Prefer English voices without excluding other installed languages.
 localVoices.sort((a,b)=>Number(!a.lang.startsWith("en"))-Number(!b.lang.startsWith("en")));
 select.replaceChildren();
 for(const [i,v] of localVoices.entries())select.append(new Option(v.name+" ("+v.lang+")",String(i)));
 if(!localVoices.length)select.append(new Option("No local voice available",""));
 else if(old!==""&&Number(old)<localVoices.length)select.value=old;
 if(!speaking)$("speech-status").textContent=localVoices.length?"Choose a local voice, test it, then press Play.":"No on-device voice is available in this browser. Try an installed system voice or another browser. Remote voices are not used.";
 speechControls();
}
function stopSpeech(report=true){
 speechRun++;speaking=false;speechPaused=false;speechUtterance=null;speechChunks=[];speechIndex=0;
 if(window.speechSynthesis)window.speechSynthesis.cancel();
 $("speech-progress").value=0;if(report)$("speech-status").textContent="Reading stopped.";speechControls();
}
function speechText(){
 const body=$("manuscript").value,scope=$("speech-scope").value;
 if(scope==="selection"){if(!selectedSpeechText)throw new Error("Select text in Manuscript first.");return selectedSpeechText;}
 const range=scopeRange(scope,body);return body.slice(range.start,range.end);
}
function startSpeech(test=false){
 if(!window.speechSynthesis||!localVoices.length)return;
 let text;try{text=test?"Hello, I'm Norbert. I'm ready to read your manuscript.":speechText();}catch(e){$("speech-status").textContent=e.message;return;}
 if(!text.trim()){$("speech-status").textContent="No text to read in this scope.";return;}
 stopSpeech(false);const run=++speechRun;
 // Short passages reduce browser speech-engine stalls. Do not send audio or text to a server.
 speechChunks=(text.match(/[\s\S]{1,220}(?:\s+|$)|[\s\S]{1,220}/gu)||[]).map(s=>s.trim()).filter(Boolean);
 if(!speechChunks.length)return;
 const voice=localVoices[Number($("speech-voice").value)]||localVoices[0];
 if(!voice?.localService)return;
 const rate=Number($("speech-rate").value);speaking=true;speechIndex=0;speechControls();
 function speakNext(){
  if(run!==speechRun||!speaking)return;
  if(speechIndex>=speechChunks.length){speaking=false;speechPaused=false;$("speech-progress").value=100;$("speech-status").textContent="Reading complete.";speechControls();return;}
  const utterance=new SpeechSynthesisUtterance(speechChunks[speechIndex]);speechUtterance=utterance;
  utterance.voice=voice;utterance.lang=voice.lang;utterance.rate=rate;
  $("speech-progress").value=100*speechIndex/speechChunks.length;
  $("speech-status").textContent="Norbert is reading passage "+(speechIndex+1)+" of "+speechChunks.length+".";
  utterance.onend=()=>{if(run===speechRun){speechIndex++;speakNext();}};
  utterance.onerror=()=>{if(run===speechRun){speaking=false;speechPaused=false;speechControls();$("speech-status").textContent="The browser could not play this local voice. Try Test voice or choose another voice.";}};
  window.speechSynthesis.speak(utterance);
 }
 speakNext();
}
function toggleSpeechPause(){
 if(!speaking)return;
 if(speechPaused){window.speechSynthesis.resume();speechPaused=false;$("speech-status").textContent="Reading resumed.";}
 else{window.speechSynthesis.pause();speechPaused=true;$("speech-status").textContent="Reading paused.";}
 speechControls();
}

/* Advisory AI only. No automatic manuscript context, file access or tool execution. */
let aiConfigured=false,aiBusy=false,aiHistory=[],aiEpoch=0;
function resetAI(){
 aiEpoch++;aiConfigured=false;aiBusy=false;aiHistory=[];$("norbert-ai").checked=false;$("ai-choice").hidden=true;
 $("norbert-ai-status").textContent="Built-in help · Your manuscript is never sent automatically.";
}
async function loadAI(){
 const account=session;try{
  const data=await json("/api/norbert/status");if(!session||session!==account)return;
  aiConfigured=!!data.configured;$("ai-choice").hidden=!aiConfigured;
  $("norbert-ai-status").textContent=aiConfigured?"Optional AI configured. Enable it and use AI: before a question to ask the model directly. It receives only typed AI chat, not your manuscript.":"Built-in help · Optional server AI is not configured. Your manuscript is never sent automatically.";
 }catch{}
}
async function askAI(question){
 if(!aiConfigured||!$("norbert-ai").checked||aiBusy)return false;
 const account=session,epoch=aiEpoch;aiBusy=true;
 norbertMessage("Thinking…");const pending=$("norbert-chat").lastElementChild;
 try{
  const result=await json("/api/norbert/chat",{method:"POST",body:JSON.stringify({question,history:aiHistory.slice(-8)})});
  if(session!==account||epoch!==aiEpoch)return true;
  if(pending?.isConnected)pending.remove();
  norbertMessage(result.answer);
  aiHistory.push({role:"user",content:question.slice(0,1500)},{role:"assistant",content:result.answer.slice(0,2000)});aiHistory=aiHistory.slice(-8);
 }catch(e){if(epoch===aiEpoch){if(pending?.isConnected)pending.remove();norbertMessage(e.message);}}
 finally{if(epoch===aiEpoch)aiBusy=false;}
 return true;
}
function initFeatures(){
 $("mode-rich").onclick=()=>setEditorMode("rich");
 $("rich-editor").addEventListener("input",commitRich);
 $("rich-editor").addEventListener("paste",e=>{e.preventDefault();document.execCommand("insertText",false,e.clipboardData.getData("text/plain"));commitRich();});
 $("rich-editor").addEventListener("drop",e=>e.preventDefault());
 document.querySelectorAll("[data-rich-command]").forEach(b=>{
  b.onmousedown=e=>e.preventDefault();
  b.onclick=()=>{if(editorMode!=="rich")return;$("rich-editor").focus();document.execCommand("styleWithCSS",false,false);document.execCommand(b.dataset.richCommand,false,null);commitRich();};
 });
 for(const id of ["page-editor","manuscript","rich-editor"]){
  $(id).addEventListener("select",rememberEditorPosition);$(id).addEventListener("keyup",rememberEditorPosition);$(id).addEventListener("pointerup",rememberEditorPosition);
 }
 $("chapter-jump").onchange=jumpChapter;
 $("proofread-open").onclick=()=>chooseBulk("grammar");
 $("reader-open").onclick=()=>{rememberEditorPosition();requestView("reader");};
 $("bulk-operation").onchange=()=>{clearBulk();$("after-dialogue").value="";$("bulk-exact").hidden=$("bulk-operation").value!=="exact";};
 $("bulk-scope").onchange=()=>{clearBulk();$("after-dialogue").value="";};
 $("bulk-find").oninput=$("bulk-replace").oninput=()=>{clearBulk();$("after-dialogue").value="";};
 $("dialogue-preview").onclick=()=>runBulkPreview();
 $("dialogue-apply").onclick=applyBulkReview;
 $("bulk-select-all").onclick=()=>{if(bulkReview){bulkReview.items.forEach(x=>x.checked=true);paintBulk();}};
 $("bulk-select-none").onclick=()=>{if(bulkReview){bulkReview.items.forEach(x=>x.checked=false);paintBulk();}};
 $("bulk-prev").onclick=()=>{if(bulkReview){bulkPage=Math.max(0,bulkPage-1);paintBulk();}};
 $("bulk-next").onclick=()=>{if(bulkReview){bulkPage++;paintBulk();}};
 $("find-review").onclick=reviewFindMatches;
 $("reader-prev").onclick=()=>readerMove(-1);$("reader-next").onclick=()=>readerMove(1);
 $("reader-mode").onchange=()=>renderReader();$("reader-zoom").onchange=()=>renderReader();
 $("reader-refresh").onclick=()=>openReading(true);
 $("speech-open").onclick=()=>$("speech-panel").scrollIntoView({block:"start"});
 $("reader-go-form").onsubmit=e=>{e.preventDefault();const n=Number($("reader-page").value);if(readerMeta&&Number.isInteger(n)&&n>=1&&n<=readerMeta.count){readerPage=n;renderReader();}};
 $("speech-rate").oninput=()=>$("speech-rate-label").textContent=Number($("speech-rate").value).toFixed(1)+"×";
 $("speech-test").onclick=()=>startSpeech(true);$("speech-play").onclick=()=>startSpeech(false);
 $("speech-pause").onclick=toggleSpeechPause;$("speech-stop").onclick=()=>stopSpeech();
 if(window.speechSynthesis)window.speechSynthesis.addEventListener("voiceschanged",loadVoices);
 loadVoices();
 window.addEventListener("pagehide",()=>stopSpeech(false));
}
