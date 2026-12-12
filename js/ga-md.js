/* Soulighting AI Workflow Center · js/ga-md.js — GPT Agent 回复的 Markdown 显示：标题、列表、粗体、行内代码、代码块（带复制）、表格、引用、链接。先转义再排版，不执行任何 HTML */
'use strict';
(function(){
const GA=window.GA;if(!GA)return;
GA.codes=[];
const inline=s=>esc(s)
  .replace(/`([^`\n]+)`/g,'<code>$1</code>')
  .replace(/\*\*([^*\n]+)\*\*/g,'<b>$1</b>')
  .replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g,'$1<i>$2</i>')
  .replace(/\[([^\]\n]+)\]\((https?:\/\/[^)\s]+)\)/g,'<a href="$2" target="_blank" rel="noopener">$1</a>');
function codeBlock(lang,code){
  if(GA.codes.length>400)GA.codes=[];GA.codes.push(code);
  return `<div class="gc-code"><div class="gc-codeh"><span data-notr>${esc(lang||'代码')}</span><button class="ghost sm" data-act="gaCopyCode" data-v="${GA.codes.length-1}">复制代码</button></div><pre><code data-notr>${esc(code)}</code></pre></div>`;}
function table(rows){
  const cells=r=>r.replace(/^\s*\|/,'').replace(/\|\s*$/,'').split('|').map(c=>c.trim());
  const head=cells(rows[0]),body=rows.slice(2).map(cells);
  return `<div class="gc-tw"><table><thead><tr>${head.map(c=>`<th>${inline(c)}</th>`).join('')}</tr></thead><tbody>${body.map(r=>`<tr>${r.map(c=>`<td>${inline(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;}
GA.md=text=>{
  if(!text)return '';
  const out=[],lines=String(text).replace(/\r/g,'').split('\n');let i=0,para=[];
  const flush=()=>{if(para.length){out.push(`<p>${para.map(inline).join('<br>')}</p>`);para=[];}};
  while(i<lines.length){
    const l=lines[i];let m;
    if((m=l.match(/^\s*```\s*([\w+-]*)\s*$/))){flush();const buf=[];i++;while(i<lines.length&&!/^\s*```\s*$/.test(lines[i]))buf.push(lines[i++]);i++;out.push(codeBlock(m[1],buf.join('\n')));continue;}
    if(/^\s*\|.*\|\s*$/.test(l)&&i+1<lines.length&&/^\s*\|?\s*:?-{2,}/.test(lines[i+1])){flush();const rows=[];while(i<lines.length&&/^\s*\|.*\|\s*$/.test(lines[i]))rows.push(lines[i++]);out.push(table(rows));continue;}
    if((m=l.match(/^(#{1,4})\s+(.*)$/))){flush();const n=Math.min(m[1].length+2,6);out.push(`<h${n}>${inline(m[2])}</h${n}>`);i++;continue;}
    if(/^\s*(-{3,}|\*{3,})\s*$/.test(l)){flush();out.push('<hr>');i++;continue;}
    if(/^\s*>\s?/.test(l)){flush();const buf=[];while(i<lines.length&&/^\s*>\s?/.test(lines[i]))buf.push(lines[i++].replace(/^\s*>\s?/,''));out.push(`<blockquote>${buf.map(inline).join('<br>')}</blockquote>`);continue;}
    if((m=l.match(/^\s*([-*•]|\d+[.)])\s+/))){flush();const ord=/\d/.test(m[1]),items=[];
      while(i<lines.length&&(m=lines[i].match(/^\s*([-*•]|\d+[.)])\s+(.*)$/))&&/\d/.test(m[1])===ord){items.push(m[2]);i++;
        while(i<lines.length&&/^\s{2,}\S/.test(lines[i])&&!/^\s*([-*•]|\d+[.)])\s+/.test(lines[i]))items[items.length-1]+='\n'+lines[i++].trim();}
      out.push(`<${ord?'ol':'ul'}>${items.map(x=>`<li>${x.split('\n').map(inline).join('<br>')}</li>`).join('')}</${ord?'ol':'ul'}>`);continue;}
    if(!l.trim()){flush();i++;continue;}
    para.push(l);i++;
  }
  flush();return out.join('');
};
A.gaCopyCode=v=>{const c=GA.codes[+v];if(c==null)return;navigator.clipboard.writeText(c).then(()=>toast('代码已复制'),()=>toast('复制失败，请手动选择'));};
})();
