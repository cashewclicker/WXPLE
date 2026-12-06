
// WXPLE branding: identify window titlebars as Microsoft Internet Explorer.
(() => {
 const observers=Components.classes['@mozilla.org/observer-service;1'].getService(Components.interfaces.nsIObserverService);
 function brandWindow(win) {
  const d=win.document,root=d.documentElement;
  if(!root||root.getAttribute('windowtype')!=='navigator:browser')return;
  const rename=()=>{
   for(const attr of ['data-title-default','data-title-private','data-content-title-default','data-content-title-private']) {
    const cur=root.getAttribute(attr);
    if(cur && cur.includes('Mozilla Firefox'))root.setAttribute(attr,cur.replace(/Mozilla Firefox/g,'Microsoft Internet Explorer'));
   }
   if(d.title && d.title.includes('Mozilla Firefox'))d.title=d.title.replace(/Mozilla Firefox/g,'Microsoft Internet Explorer');
   else if(d.title==='Firefox' || d.title==='')d.title='Microsoft Internet Explorer';
  };
  rename();
  const obs=new win.MutationObserver(rename);
  obs.observe(root,{attributes:true,attributeFilter:['title','data-title-default','data-content-title-default']});
  const titleEl=d.querySelector('title');
  if(titleEl)obs.observe(titleEl,{childList:true,characterData:true,subtree:true});
  win.addEventListener('unload',()=>obs.disconnect(),{once:true});
 }
 observers.addObserver({observe(win){try{brandWindow(win);}catch(e){Cu.reportError(e);}}},'browser-delayed-startup-finished');
})();
