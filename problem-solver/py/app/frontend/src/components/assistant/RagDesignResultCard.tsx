import React, { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useToast } from "@/hooks/use-toast";
import { api } from "@/library/utils";
import {
  Activity,
  Copy,
  Cpu,
  Download,
  FileCode,
  GitCompare,
  HardDrive,
} from "lucide-react";

interface RagDesignResultCardProps {
  data: Record<string, any>;
}

const RagDesignResultCard: React.FC<RagDesignResultCardProps> = ({ data }) => {
  const { toast } = useToast();
  const hasHardwareDiff = Boolean(data?.hardware_diff?.changes?.length);
  const [activeTab, setActiveTab] = useState<string>(hasHardwareDiff ? "hardware" : "models");

  const primary = data?.deployment_plan?.primary ?? null;
  const fallback = data?.deployment_plan?.fallback ?? null;
  const modelSets: any[] = Array.isArray(data?.model_sets) ? data.model_sets : [];
  const rejectedReasons: string[] = Array.isArray(data?.rejected_reasons) ? data.rejected_reasons : [];
  const traceEvents: any[] = Array.isArray(data?.trace) ? data.trace : [];
  const reflection = data?.reflection ?? null;

  const copyText = (text: string, label: string) => {
    navigator.clipboard.writeText(text);
    toast({ title: `${label} скопировано` });
  };

  const handleDownload = async (format: "json" | "yaml") => {
    const projectId = String(data?.project_id || "rag-project");
    try {
      const content = await api.exportRagProject(projectId, format);
      const blob = new Blob([content], {
        type: format === "yaml" ? "application/x-yaml;charset=utf-8" : "application/json;charset=utf-8",
      });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `${projectId}.${format}`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      toast({ title: `Спецификация ${format.toUpperCase()} скачана` });
    } catch (err) {
      toast({
        variant: "destructive",
        title: "Ошибка экспорта",
        description: err instanceof Error ? err.message : "Не удалось скачать файл",
      });
    }
  };

  const renderInferenceBlock = (title: string, option: any) => {
    if (!option) {
      return (
        <div className="rounded-md border p-2.5 text-xs text-muted-foreground">
          {title}: конфигурация не сформирована.
        </div>
      );
    }

    const components = [option.llm, option.embedding, option.reranker].filter(Boolean);
    return (
      <div className="rounded-md border p-3 space-y-2.5 bg-background min-w-0">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="min-w-0">
            <p className="text-xs font-semibold">{title}</p>
            <p className="font-mono text-[10px] text-muted-foreground break-all">{option.id}</p>
          </div>
          <div className="flex flex-wrap gap-1">
            <Badge variant={option.status === "estimated_fit" ? "default" : "secondary"} className="text-[10px]">
              {option.status}
            </Badge>
            <Badge variant="outline" className="text-[10px]">Контекст: {option.context_length}</Badge>
            <Badge variant="outline" className="text-[10px]">Сессий: {option.parallel_sessions}</Badge>
          </div>
        </div>

        <div className="space-y-2 min-w-0">
          {components.map((comp: any) => {
            const cmdLine = Array.isArray(comp.command) ? comp.command.join(" ") : "";
            return (
              <div key={comp.role} className="rounded border p-2 space-y-1.5 bg-muted/20 min-w-0">
                <div className="flex flex-wrap items-center justify-between gap-1.5">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <Badge className="text-[10px] shrink-0">{String(comp.role).toUpperCase()}</Badge>
                    <span className="font-semibold text-xs truncate">{comp.model_id}</span>
                  </div>
                  <div className="flex flex-wrap gap-1 text-[10px]">
                    <Badge variant="secondary">Engine: {comp.engine}</Badge>
                    <Badge variant="outline">Device: {String(comp.device).toUpperCase()}</Badge>
                    <Badge variant="outline">Quant: {comp.quantization}</Badge>
                  </div>
                </div>
                {cmdLine && (
                  <div className="relative w-full max-w-full rounded bg-zinc-950 text-zinc-100 p-2 pr-8 font-mono text-[10px] overflow-x-auto">
                    <code className="whitespace-pre">{cmdLine}</code>
                    <Button
                      size="icon"
                      variant="ghost"
                      className="h-6 w-6 sticky right-1 float-right -mt-0.5 text-zinc-300 hover:text-white"
                      onClick={() => copyText(cmdLine, `Команда ${String(comp.role).toUpperCase()}`)}
                    >
                      <Copy className="h-3 w-3" />
                    </Button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    );
  };

  return (
    <div className="mt-2 w-full max-w-full min-w-0 overflow-hidden rounded-lg border border-neural-accent/40 bg-background p-3 space-y-3 text-foreground shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b pb-2">
        <div className="flex items-center gap-2 text-xs min-w-0">
          <Cpu className="h-4 w-4 text-neural-accent shrink-0" />
          <span className="font-semibold truncate">Архитектура RAG-ассистента (5 агентов)</span>
          {data?.candidates_count > 0 && (
            <Badge variant="outline" className="text-[10px] shrink-0">
              Кандидатов: {data.candidates_count}
            </Badge>
          )}
        </div>
        {primary && (
          <div className="flex gap-1.5 shrink-0">
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="h-7 px-2 text-xs"
              onClick={() => handleDownload("json")}
            >
              <Download className="h-3 w-3 mr-1" />
              JSON
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="h-7 px-2 text-xs"
              onClick={() => handleDownload("yaml")}
            >
              <Download className="h-3 w-3 mr-1" />
              YAML
            </Button>
          </div>
        )}
      </div>

      <Tabs value={activeTab} onValueChange={setActiveTab} className="space-y-2.5 w-full min-w-0">
        <TabsList className="flex flex-wrap h-auto gap-1 justify-start">
          <TabsTrigger value="task" className="text-xs px-2.5 py-1">Задача</TabsTrigger>
          <TabsTrigger value="hardware" className="text-xs px-2.5 py-1">Оборудование</TabsTrigger>
          <TabsTrigger value="models" className="text-xs px-2.5 py-1">Модели</TabsTrigger>
          <TabsTrigger value="placement" className="text-xs px-2.5 py-1">Размещение</TabsTrigger>
          <TabsTrigger value="inference" className="text-xs px-2.5 py-1">Инференс</TabsTrigger>
          <TabsTrigger value="explanation" className="text-xs px-2.5 py-1">Объяснение</TabsTrigger>
          <TabsTrigger value="trace" className="text-xs px-2.5 py-1">Trace</TabsTrigger>
        </TabsList>

        <TabsContent value="task" className="min-w-0">
          {data?.requirements ? (
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs">
              <div className="rounded border p-2">
                <p className="text-muted-foreground text-[11px]">Язык</p>
                <p className="font-semibold uppercase">{data.requirements.language}</p>
              </div>
              <div className="rounded border p-2">
                <p className="text-muted-foreground text-[11px]">Домен</p>
                <p className="font-semibold">{data.requirements.domain}</p>
              </div>
              <div className="rounded border p-2">
                <p className="text-muted-foreground text-[11px]">Контекст</p>
                <p className="font-semibold">{data.requirements.max_context_length} токенов</p>
              </div>
              <div className="rounded border p-2">
                <p className="text-muted-foreground text-[11px]">Параллельные сессии</p>
                <p className="font-semibold">{data.requirements.parallel_sessions}</p>
              </div>
              <div className="rounded border p-2">
                <p className="text-muted-foreground text-[11px]">Приватность</p>
                <p className="font-semibold">
                  {data.requirements.privacy_required ? "Только локально" : "Cloud разрешён"}
                </p>
              </div>
              <div className="rounded border p-2">
                <p className="text-muted-foreground text-[11px]">Приоритеты (К/С/П)</p>
                <p className="font-semibold">
                  {data.requirements.priority_quality}/{data.requirements.priority_speed}/{data.requirements.priority_memory}
                </p>
              </div>
            </div>
          ) : (
            <p className="text-xs text-muted-foreground">Профиль требований формируется после уточнений.</p>
          )}
        </TabsContent>

        <TabsContent value="hardware" className="space-y-2.5 min-w-0">
          {data?.hardware && (
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs">
              <div className="rounded border p-2">
                <p className="text-muted-foreground text-[11px]">GPU</p>
                <p className="font-semibold break-words">{data.hardware.gpu_name || "CPU-only"}</p>
              </div>
              <div className="rounded border p-2">
                <p className="text-muted-foreground text-[11px]">VRAM / GPU</p>
                <p className="font-semibold">
                  {data.hardware.vram_gb} ГБ × {data.hardware.gpu_count}
                </p>
              </div>
              <div className="rounded border p-2">
                <p className="text-muted-foreground text-[11px]">RAM / ОС</p>
                <p className="font-semibold">
                  {data.hardware.ram_gb} ГБ • {data.hardware.os}
                </p>
              </div>
            </div>
          )}

          {hasHardwareDiff && (
            <div className="rounded border border-primary/40 p-2.5 space-y-1.5 min-w-0">
              <p className="text-xs font-semibold flex items-center gap-1.5">
                <GitCompare className="h-3.5 w-3.5 text-primary shrink-0" />
                Различия при переносе оборудования
              </p>
              <div className="w-full max-w-full overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead className="text-xs h-8">Параметр</TableHead>
                      <TableHead className="text-xs h-8">Было</TableHead>
                      <TableHead className="text-xs h-8">Стало</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {data.hardware_diff.changes.map((c: any) => (
                      <TableRow key={c.field}>
                        <TableCell className="text-xs py-1.5 font-medium">{c.label}</TableCell>
                        <TableCell className="text-xs py-1.5 text-muted-foreground">
                          {String(c.before ?? "—")}
                        </TableCell>
                        <TableCell className="text-xs py-1.5 font-semibold text-primary">
                          {String(c.after ?? "—")}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </div>
          )}
        </TabsContent>

        <TabsContent value="models" className="space-y-2.5 min-w-0">
          {modelSets.length === 0 ? (
            <p className="text-xs text-muted-foreground">Комплекты моделей не сформированы.</p>
          ) : (
            modelSets.map((ms: any) => (
              <div key={ms.set_name} className="rounded border p-2.5 space-y-1.5 min-w-0">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-xs">{ms.set_name}</span>
                  <Badge variant="secondary" className="text-[10px]">
                    Оценка весов: ~{ms.estimated_total_vram_gb} ГБ
                  </Badge>
                </div>
                <p className="text-[11px] text-muted-foreground">{ms.rationale}</p>
                <div className="w-full max-w-full overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead className="text-xs h-8">Роль</TableHead>
                        <TableHead className="text-xs h-8">Модель</TableHead>
                        <TableHead className="text-xs h-8">Параметры</TableHead>
                        <TableHead className="text-xs h-8">Контекст</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {[ms.llm, ms.embedding, ms.reranker].filter(Boolean).map((m: any) => (
                        <TableRow key={`${ms.set_name}-${m.role}`}>
                          <TableCell className="text-xs py-1.5">
                            <Badge variant="outline" className="text-[10px]">
                              {String(m.role).toUpperCase()}
                            </Badge>
                          </TableCell>
                          <TableCell className="text-xs py-1.5 font-medium">
                            <a
                              href={m.source_url}
                              target="_blank"
                              rel="noreferrer"
                              className="text-primary hover:underline break-all"
                            >
                              {m.model_id}
                            </a>
                          </TableCell>
                          <TableCell className="text-xs py-1.5">
                            {m.parameters_count_b?.value != null ? `${m.parameters_count_b.value}B` : "unknown"}
                          </TableCell>
                          <TableCell className="text-xs py-1.5">
                            {m.context_length?.value ?? "unknown"}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              </div>
            ))
          )}

          {rejectedReasons.length > 0 && (
            <details className="text-xs rounded border p-2">
              <summary className="cursor-pointer font-medium text-muted-foreground">
                Отклонённые варианты ({rejectedReasons.length})
              </summary>
              <ul className="list-disc pl-5 mt-1.5 space-y-1 text-[11px] text-muted-foreground">
                {rejectedReasons.map((r, idx) => (
                  <li key={idx}>{r}</li>
                ))}
              </ul>
            </details>
          )}
        </TabsContent>

        <TabsContent value="placement" className="space-y-2.5 min-w-0">
          {!primary ? (
            <p className="text-xs text-muted-foreground">План размещения отсутствует.</p>
          ) : (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
                <div className="rounded border p-2.5">
                  <p className="text-muted-foreground flex items-center gap-1 text-[11px]">
                    <HardDrive className="h-3.5 w-3.5 text-primary shrink-0" />
                    Видеопамять (VRAM)
                  </p>
                  <p className="text-base font-bold mt-0.5">
                    {primary.memory.required_vram_gb ?? "?"} / {primary.memory.available_vram_gb} GiB
                  </p>
                </div>
                <div className="rounded border p-2.5">
                  <p className="text-muted-foreground flex items-center gap-1 text-[11px]">
                    <Cpu className="h-3.5 w-3.5 text-primary shrink-0" />
                    Системная память (RAM)
                  </p>
                  <p className="text-base font-bold mt-0.5">
                    {primary.memory.required_ram_gb ?? "?"} / {primary.memory.available_ram_gb} GiB
                  </p>
                </div>
              </div>
              <div className="w-full max-w-full overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead className="text-xs h-8">Слагаемое</TableHead>
                      <TableHead className="text-xs h-8">GiB</TableHead>
                      <TableHead className="text-xs h-8">Статус</TableHead>
                      <TableHead className="text-xs h-8">Формула / источник</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {(primary.memory.factors || []).map((f: any) => (
                      <TableRow key={f.name}>
                        <TableCell className="font-mono text-[10px] py-1">{f.name}</TableCell>
                        <TableCell className="text-xs font-semibold py-1">
                          {f.value_gb !== null && f.value_gb !== undefined ? Number(f.value_gb).toFixed(3) : "unknown"}
                        </TableCell>
                        <TableCell className="text-xs py-1">
                          <Badge variant="outline" className="text-[10px]">{f.status}</Badge>
                        </TableCell>
                        <TableCell className="text-[10px] text-muted-foreground py-1">
                          {f.formula} ({f.source})
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </>
          )}
        </TabsContent>

        <TabsContent value="inference" className="space-y-2.5 min-w-0">
          {renderInferenceBlock("Основная конфигурация (Primary)", primary)}
          {renderInferenceBlock("Резервная / экономичная конфигурация (Fallback)", fallback)}
        </TabsContent>

        <TabsContent value="explanation" className="space-y-2.5 text-xs min-w-0">
          {primary && (
            <div className="rounded border p-2.5 space-y-1.5">
              <p className="font-semibold">Обоснование выбора</p>
              <p className="break-words">{primary.explanation}</p>
            </div>
          )}
          {reflection && (
            <div className="rounded border p-2.5 space-y-2 min-w-0">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold flex items-center gap-1">
                  <FileCode className="h-3.5 w-3.5 text-primary shrink-0" />
                  Запись в память OSTIS (Агент 5)
                </span>
                <Badge className="text-[10px]">{reflection.overall_epistemic_status}</Badge>
              </div>
              {data?.scs_code && (
                <div className="space-y-1 min-w-0">
                  <div className="flex justify-end">
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-6 text-[11px]"
                      onClick={() => copyText(String(data.scs_code), "SCs-код")}
                    >
                      <Copy className="h-3 w-3 mr-1" />
                      Копировать SCs
                    </Button>
                  </div>
                  <pre className="w-full max-w-full rounded bg-zinc-950 text-zinc-100 p-2 text-[10px] overflow-x-auto max-h-44">
                    {data.scs_code}
                  </pre>
                </div>
              )}
            </div>
          )}
        </TabsContent>

        <TabsContent value="trace" className="min-w-0">
          <div className="space-y-1.5 min-w-0">
            <p className="text-xs font-semibold flex items-center gap-1">
              <Activity className="h-3.5 w-3.5 text-primary shrink-0" />
              Сквозная трасса агентов (1 → 5)
            </p>
            <div className="w-full max-w-full overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="text-xs h-8">Агент</TableHead>
                    <TableHead className="text-xs h-8">Шаг</TableHead>
                    <TableHead className="text-xs h-8">Детали</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {traceEvents.map((ev: any, idx: number) => (
                    <TableRow key={`${ev.step}-${idx}`}>
                      <TableCell className="text-xs font-semibold py-1 whitespace-nowrap">{ev.agent}</TableCell>
                      <TableCell className="font-mono text-[10px] py-1 whitespace-nowrap">{ev.step}</TableCell>
                      <TableCell className="text-xs py-1">{ev.details}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
};

export default RagDesignResultCard;