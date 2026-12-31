// Record only our own canvas and optionally a local soundtrack. No screen or mic access.
async function saveFilm({host, name, seconds, draw, audioURL, done}){
  const sheet=document.createElement('dialog');
  sheet.setAttribute('aria-label','下载视频');
  sheet.style.cssText='padding:22px;border:0;border-radius:20px;width:min(680px,75vw);background:#fffaf0;color:#17483f;font:16px/1.6 system-ui;text-align:center';
  sheet.innerHTML='<canvas width="1920" height="1080" style="display:block;width:100%;height:auto;position:static;border-radius:8px"></canvas><p role="status" style="font:16px/1.6 system-ui;margin:14px auto">正在准备本地视频…</p><progress style="width:95%;display:block;margin:0 auto 18px" max="1" value="0"></progress><a hidden style="color:inherit;margin-right:22px;text-decoration:underline">保存视频</a><button style="font:inherit;border:1px solid #17483f44;border-radius:24px;padding:6px 22px;cursor:pointer;color:inherit;background:transparent">取消</button>';
  host.append(sheet);sheet.showModal();
  const q=sel=>sheet.querySelector(sel), canvas=q('canvas'),ctx=canvas.getContext('2d',{alpha:false});
  const text=q('p'),bar=q('progress'),link=q('a'),close=q('button');
  let stream,rec,frame,ac,url,sound,closed=false,finished=false;
  const parts=[];
  function clean(){
    cancelAnimationFrame(frame);
    if(rec&&rec.state!=='inactive')rec.stop();
    stream?.getTracks().forEach(t=>t.stop());
    if(ac&&ac.state!=='closed')ac.close().catch(()=>{});
    document.removeEventListener('visibilitychange',hidden);
    done?.();
  }
  function finish(message){
    if(finished)return;
    finished=true;clean();text.textContent=message;close.textContent='关闭';
  }
  function hidden(){if(document.hidden)finish('已停止导出。请保持页面可见，重新下载完整视频。')}
  document.addEventListener('visibilitychange',hidden);
  sheet.onclose=()=>{
    closed=true;finish('已取消');
    if(url)setTimeout(()=>URL.revokeObjectURL(url),60000);
    sheet.remove();
  };
  close.onclick=()=>sheet.close();
  sheet.addEventListener('keydown',e=>e.stopPropagation());
  sheet.addEventListener('click',e=>e.stopPropagation());
  try{
    const mime=window.MediaRecorder&&['video/mp4;codecs=avc1.420028'+(audioURL?',mp4a.40.2':''),'video/mp4','video/webm;codecs=vp9'+(audioURL?',opus':''),'video/webm'].find(m=>MediaRecorder.isTypeSupported(m));
    if(!mime||!canvas.captureStream){finish('这个浏览器无法导出视频，请用近期版本的 Chrome 或 Edge。');return}
    stream=canvas.captureStream(30);
    if(audioURL){
      ac=new AudioContext();
      await ac.resume();
      const response=await fetch(audioURL);
      if(!response.ok)throw Error();
      const buffer=await ac.decodeAudioData(await response.arrayBuffer());
      if(closed||finished)return;
      sound=ac.createBufferSource();sound.buffer=buffer;sound.loop=true;
      const gain=ac.createGain(),dest=ac.createMediaStreamDestination();
      sound.connect(gain).connect(dest);stream.addTrack(dest.stream.getAudioTracks()[0]);
      gain.gain.value=.46;
      const fade=Math.min(2.6,seconds);
      gain.gain.setValueCurveAtTime(Float32Array.from({length:64},(_,i)=>.46*Math.cos(i*Math.PI/126)**2),ac.currentTime+seconds-fade,fade);
    }
    if(finished)return;
    rec=new MediaRecorder(stream,{mimeType:mime,videoBitsPerSecond:6000000});
    rec.ondataavailable=e=>{if(e.data.size)parts.push(e.data)};
    rec.onerror=()=>finish('视频编码失败，请换用 Chrome 或 Edge 重试。');
    rec.onstop=()=>{
      if(finished||closed)return;
      if(!parts.length){finish('没有录到画面，请重新导出。');return}
      const ext=mime.includes('mp4')?'mp4':'webm';
      url=URL.createObjectURL(new Blob(parts,{type:'video/'+ext}));
      link.href=url;link.download=name+'.'+ext;link.hidden=false;link.textContent='保存 '+ext.toUpperCase();
      finish('视频已生成。若没有自动下载，请点击保存。');
      link.click();
    };
    draw(ctx,0);rec.start(1000);sound?.start();
    const start=performance.now();
    function tick(){
      if(finished)return;
      const t=Math.min(seconds,(performance.now()-start)/1000);
      try{draw(ctx,t)}catch{finish('画面生成失败，请检查本地素材。');return}
      bar.value=t/seconds;
      text.textContent='正在导出完整短片，剩余约 '+Math.ceil(seconds-t)+' 秒。请保持页面可见。';
      if(t<seconds)frame=requestAnimationFrame(tick);
      else if(rec.state!=='inactive')rec.stop();
    }
    frame=requestAnimationFrame(tick);
  }catch{finish('导出失败，请检查本地配乐和浏览器的视频录制支持。')}
}
