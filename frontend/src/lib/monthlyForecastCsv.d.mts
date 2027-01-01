export type MonthlyForecastCsvRow={month:string;actual:string;metric:string;unit:string;scope:string;evidence_id:string;kind:string;closed:true;calendar:string};
export function parseMonthlyForecastRows(text:string):MonthlyForecastCsvRow[];
