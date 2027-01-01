// Strict CSV adapter for the evidence-bearing monthly forecast only.
// Generic specialist CSV parsing remains unchanged.
const FIELDS=["month","actual","metric","unit","scope","evidence_id","kind","closed","calendar"];

function cells(line) {
  const out=[];
  let index=0;
  while(index<=line.length){
    let value="";
    if(line[index]==='"'){
      index++;
      let closed=false;
      while(index<line.length){
        if(line[index]==='"'){
          if(line[index+1]==='"'){value+='"';index+=2;continue;}
          index++;closed=true;break;
        }
        value+=line[index++];
      }
      if(!closed || (index<line.length && line[index]!==","))throw Error("Use a complete quoted CSV field on one line.");
    }else{
      while(index<line.length && line[index]!==","){
        if(line[index]==='"')throw Error("Quote an entire CSV field when it contains quotes.");
        value+=line[index++];
      }
    }
    out.push(value);
    if(index===line.length)break;
    index++;
  }
  return out;
}

export function parseMonthlyForecastRows(text){
  if(typeof text!=="string" || text.length>1024*1024)throw Error("Use a bounded monthly actuals CSV.");
  const lines=text.replace(/^\uFEFF/,"").replace(/\r?\n$/,"").split(/\r?\n/);
  const columns=cells(lines.shift()??"");
  if(columns.length!==FIELDS.length || new Set(columns).size!==FIELDS.length || FIELDS.some(name=>!columns.includes(name)))
    throw Error("Monthly forecast CSV requires exactly: "+FIELDS.join(", ")+".");
  if(lines.length<6 || lines.length>120)throw Error("Supply 6–120 contiguous closed monthly actuals.");
  return lines.map((line,index)=>{
    const values=cells(line);
    if(values.length!==columns.length || values.some(value=>value===""))throw Error("Complete every CSV field on row "+(index+2)+".");
    const row=Object.fromEntries(columns.map((name,i)=>[name,values[i]]));
    if(row.closed!=="true")throw Error("Each monthly CSV row must explicitly use closed=true.");
    if(row.kind!=="actual" || row.calendar!=="UTC")throw Error("Only actual rows with calendar UTC are supported.");
    if(!/^[0-9]{4}-(?:0[1-9]|1[0-2])$/.test(row.month) || !/^[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)$/.test(row.actual))
      throw Error("Use YYYY-MM months and plain decimal actuals, with no currency symbols or thousands separators.");
    return {...row,closed:true};
  });
}
