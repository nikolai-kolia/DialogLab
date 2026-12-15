async (mode,id,first=0,last=Infinity,speed=1)=>{
 const code='T'+String(id).padStart(2,'0');
 const exec=async cmd=>{
 const o=await tools.exec_command({cmd,workdir:"/workspace/DialogLab",max_output_tokens:5000000});
 if(o.exit_code!==0)throw Error(o.output.slice(-350));return o.output.trim()};
 const c='python research/intake/shevelev/full/capture.py ';
 const list=JSON.parse(await exec(c+'plan '+mode+' '+code));
 text([code,list.length,'part, start ms, end ms, channel']);
 for(let i=first;i<=Math.min(list.length-1,last);i++){
 let cmd=c+'read '+mode+' '+code+' '+i;
 if(speed!==1)cmd+=' | python research/intake/shevelev/full/tempo.py '+speed;
 const s=await exec(cmd);
 if(!s.startsWith('UklG'))throw Error(s.slice(-60));
 text([i,...list[i]]);audio({type:'audio',data:s,mimeType:'audio/wav'});
 await exec(c+'heard '+mode+' '+code+' '+i);
 }
}
