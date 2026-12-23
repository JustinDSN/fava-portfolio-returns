import { useQuery, UseQueryResult } from "@tanstack/react-query";
import { MetricName } from "../components/MetricSelection";
import { useFavaFilterSearchParams } from "../routes/__root";
import { fetchJSON } from "./api";
import { InvestmentId } from "./config";

export type Series = [string, number][];
// the value is null if the metric is not available, e.g. if there is no IRR
export type OptionalSeries = [string, number | null][];

interface MetricValuesRequest {
  investmentFilter: InvestmentId[];
  targetCurrency: string;
  metric: MetricName;
  interval: "series" | "rolling_1y" | "heatmap" | "yearly" | "periods";
}

export interface MetricValuesResponse {
  series: OptionalSeries;
}

export function useMetricValues(request: MetricValuesRequest): UseQueryResult<MetricValuesResponse> {
  const params = useFavaFilterSearchParams();
  params.set("investments", request.investmentFilter.join(","));
  params.set("currency", request.targetCurrency);
  params.set("metric", request.metric);
  params.set("interval", request.interval);
  const url = `metric_values?${params}`;

  return useQuery({
    queryKey: [url],
    queryFn: () => fetchJSON<MetricValuesResponse>(url),
  });
}
