async(id,first=0,last=Infinity,speed=1,show=true)=>{
 const code='T'+String(id).padStart(2,'0');
 const exec=async cmd=>{
 const o=await tools.exec_command({cmd,workdir:"/workspace/DialogLab",max_output_tokens:5000000});
 if(o.exit_code!==0)throw Error(o.output.slice(-400));return o.output.trim()};
 const c='python research/intake/shevelev/full/replay.py ';
 const list=JSON.parse(await exec(c+'plan '+code));const n=list.at(-1)[0]+1;
 text([code,n]);if(show)text(await exec(c+'show '+code+' '+first+' '+Math.min(last,n-1)));
 for(let [i,a,b,ch] of list.filter(x=>x[0]>=first&&x[0]<=last)){
 let cmd=c+'read '+code+' '+i+' '+ch;
 if(speed!==1)cmd+=' | python research/intake/shevelev/full/tempo.py '+speed;
 const s=await exec(cmd);if(!s.startsWith('UklG'))throw Error(s.slice(-60));
 text([i,a,b,ch]);audio({type:'audio',data:s,mimeType:'audio/wav'});
 await exec(c+'heard '+code+' '+i+' '+ch);
 }
}
