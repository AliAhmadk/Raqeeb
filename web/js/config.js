/* عنوان الـAPI: على الدومين الثابت (GitHub Pages) يشير إلى الخادم المنفصل، وإلا نفس الأصل. */
(function(){
  var h=location.hostname;
  window.RAQEEB_API = (h==='raqeeb.it.com'||h==='www.raqeeb.it.com') ? 'https://api.raqeeb.it.com' : '';
})();
