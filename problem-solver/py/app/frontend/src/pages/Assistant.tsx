import React, { useState, useCallback } from "react";
import { Link } from "react-router-dom";
import MainLayout from "@/components/layout/MainLayout";
import ChatInterface from "@/components/assistant/ChatInterface";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { useToast } from "@/hooks/use-toast";
import {
  Lightbulb,
  BookOpen,
  History,
  Database,
  Layers,
  ExternalLink,
  ArrowUpRight,
  Copy,
  Loader2,
} from "lucide-react";
import { api, cn, type ChatMode, type DialogInfo } from "@/library/utils";

const MODE_BADGES: Record<string, string> = {
  rag_designer: "RAG",
  designer: "Модель",
  consultant: "Поиск",
  auto: "Авто",
};

function formatRelativeTime(isoDate: string): string {
  const date = new Date(isoDate);
  if (Number.isNaN(date.getTime())) return "";
  const diffSec = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));
  if (diffSec < 60) return "только что";
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin} мин назад`;
  const diffHours = Math.floor(diffMin / 60);
  if (diffHours < 24) return `${diffHours} ч назад`;
  const diffDays = Math.floor(diffHours / 24);
  if (diffDays === 1) return "вчера";
  return date.toLocaleDateString("ru-RU", { day: "2-digit", month: "2-digit" });
}

const Assistant = () => {
  const { toast } = useToast();
  const [prefillPrompt, setPrefillPrompt] = useState<{
    text: string;
    mode?: ChatMode;
    nonce: number;
  } | null>(null);
  const [externalSelectSession, setExternalSelectSession] = useState<{
    id: string;
    nonce: number;
  } | null>(null);
  const [isRightPanelOpen, setIsRightPanelOpen] = useState(true);
  const [recentDialogs, setRecentDialogs] = useState<DialogInfo[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);

  const [ostisModalOpen, setOstisModalOpen] = useState(false);
  const [ostisCases, setOstisCases] = useState<any[]>([]);
  const [isLoadingOstis, setIsLoadingOstis] = useState(false);

  const insertPrompt = (text: string, mode?: ChatMode) => {
    setPrefillPrompt({ text, mode, nonce: Date.now() });
  };

  const handleDialogsChange = useCallback((items: DialogInfo[], currentId: string | null) => {
    setRecentDialogs(items);
    setActiveSessionId(currentId);
  }, []);

  const handleOpenOstisRegistry = async () => {
    setOstisModalOpen(true);
    setIsLoadingOstis(true);
    try {
      const items = await api.listOstisCases();
      setOstisCases(Array.isArray(items) ? items : []);
    } catch (err) {
      toast({
        variant: "destructive",
        title: "Не удалось загрузить кейсы OSTIS",
        description: err instanceof Error ? err.message : "Ошибка запроса",
      });
    } finally {
      setIsLoadingOstis(false);
    }
  };

  const copyScs = (scsCode: string) => {
    navigator.clipboard.writeText(scsCode);
    toast({ title: "SCs-код скопирован" });
  };

  return (
    <MainLayout>
      <div className="container mx-auto px-4 md:px-6 py-4 flex flex-col h-[calc(100vh-3.5rem)] overflow-hidden">
        <div className="shrink-0 mb-3 flex items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold tracking-tight">ИИ-ассистент</h1>
            <p className="text-xs text-muted-foreground">
              Интеллектуальный помощник для разработки нейронных сетей и RAG-ассистентов
            </p>
          </div>
        </div>

        <div className="flex-1 min-h-0 flex gap-4 overflow-hidden">
          <div className="flex-1 min-w-0 h-full">
            <ChatInterface
              prefillPrompt={prefillPrompt}
              externalSelectSession={externalSelectSession}
              onDialogsChange={handleDialogsChange}
              isRightPanelOpen={isRightPanelOpen}
              onToggleRightPanel={() => setIsRightPanelOpen((prev) => !prev)}
            />
          </div>

          {isRightPanelOpen && (
            <aside className="w-80 xl:w-96 shrink-0 h-full flex flex-col gap-3 overflow-y-auto pr-1">
              <Card className="shrink-0">
                <CardHeader className="py-3 px-4">
                  <CardTitle className="flex items-center gap-2 text-base">
                    <Lightbulb className="h-4 w-4 text-neural-accent" />
                    Подсказки
                  </CardTitle>
                  <CardDescription className="text-xs">
                    Примеры запросов к ассистенту
                  </CardDescription>
                </CardHeader>
                <CardContent className="px-4 pb-3 pt-0">
                  <Tabs defaultValue="rag">
                    <TabsList className="grid grid-cols-4 h-8">
                      <TabsTrigger value="rag" className="text-xs">
                        RAG
                      </TabsTrigger>
                      <TabsTrigger value="general" className="text-xs">
                        Общие
                      </TabsTrigger>
                      <TabsTrigger value="models" className="text-xs">
                        Модели
                      </TabsTrigger>
                      <TabsTrigger value="code" className="text-xs">
                        Код
                      </TabsTrigger>
                    </TabsList>

                    <TabsContent value="rag" className="space-y-1.5 pt-2">
                      <div
                        onClick={() =>
                          insertPrompt(
                            "Требуется локальный русскоязычный RAG-ассистент по внутренней технической документации. Одновременно работают LLM, embedding и reranker. Данные нельзя передавать во внешние API. Сервер: NVIDIA GeForce RTX 5090, 64 ГБ RAM, Linux. Приоритет качество ответа при сохранении интерактивной скорости. Ожидается до пяти параллельных пользовательских сессий.",
                            "rag_designer"
                          )
                        }
                        className="text-xs p-2 rounded bg-muted/50 cursor-pointer hover:bg-muted transition-colors"
                      >
                        Сценарий 1: RAG-ассистент на RTX 5090 (32 ГБ VRAM)
                      </div>
                      <div
                        onClick={() =>
                          insertPrompt(
                            "Решение необходимо перенести на рабочую станцию с NVIDIA GeForce RTX 4090, 24 ГБ VRAM и 64 ГБ RAM. Требования к локальному запуску сохраняются. Допускается снижение параллелизма и использование CPU для embedding или reranker.",
                            "rag_designer"
                          )
                        }
                        className="text-xs p-2 rounded bg-muted/50 cursor-pointer hover:bg-muted transition-colors"
                      >
                        Сценарий 2: Перенос на RTX 4090 (24 ГБ VRAM)
                      </div>
                      <div
                        onClick={() =>
                          insertPrompt(
                            "Нужен корпоративный ассистент для поиска по базе файлов компании.",
                            "rag_designer"
                          )
                        }
                        className="text-xs p-2 rounded bg-muted/50 cursor-pointer hover:bg-muted transition-colors"
                      >
                        Тест уточняющих вопросов (Агент 1)
                      </div>
                    </TabsContent>

                    <TabsContent value="general" className="space-y-1.5 pt-2">
                      <div
                        onClick={() =>
                          insertPrompt("Какую архитектуру выбрать для классификации изображений?")
                        }
                        className="text-xs p-2 rounded bg-muted/50 cursor-pointer hover:bg-muted transition-colors"
                      >
                        Какую архитектуру выбрать для классификации изображений?
                      </div>
                      <div
                        onClick={() => insertPrompt("В чем разница между CNN и RNN?")}
                        className="text-xs p-2 rounded bg-muted/50 cursor-pointer hover:bg-muted transition-colors"
                      >
                        В чем разница между CNN и RNN?
                      </div>
                      <div
                        onClick={() => insertPrompt("Как улучшить точность моей модели?")}
                        className="text-xs p-2 rounded bg-muted/50 cursor-pointer hover:bg-muted transition-colors"
                      >
                        Как улучшить точность моей модели?
                      </div>
                    </TabsContent>

                    <TabsContent value="models" className="space-y-1.5 pt-2">
                      <div
                        onClick={() => insertPrompt("Какая модель лучше для распознавания лиц?")}
                        className="text-xs p-2 rounded bg-muted/50 cursor-pointer hover:bg-muted transition-colors"
                      >
                        Какая модель лучше для распознавания лиц?
                      </div>
                      <div
                        onClick={() => insertPrompt("Создай модель для классификации новостей")}
                        className="text-xs p-2 rounded bg-muted/50 cursor-pointer hover:bg-muted transition-colors"
                      >
                        Создай модель для классификации новостей
                      </div>
                      <div
                        onClick={() => insertPrompt("Как использовать трансферное обучение?")}
                        className="text-xs p-2 rounded bg-muted/50 cursor-pointer hover:bg-muted transition-colors"
                      >
                        Как использовать трансферное обучение?
                      </div>
                    </TabsContent>

                    <TabsContent value="code" className="space-y-1.5 pt-2">
                      <div
                        onClick={() => insertPrompt("Пример кода для сверточной сети на TensorFlow")}
                        className="text-xs p-2 rounded bg-muted/50 cursor-pointer hover:bg-muted transition-colors"
                      >
                        Пример кода для сверточной сети на TensorFlow
                      </div>
                      <div
                        onClick={() => insertPrompt("Как реализовать слой внимания?")}
                        className="text-xs p-2 rounded bg-muted/50 cursor-pointer hover:bg-muted transition-colors"
                      >
                        Как реализовать слой внимания?
                      </div>
                      <div
                        onClick={() => insertPrompt("Оптимизация гиперпараметров с помощью кода")}
                        className="text-xs p-2 rounded bg-muted/50 cursor-pointer hover:bg-muted transition-colors"
                      >
                        Оптимизация гиперпараметров с помощью кода
                      </div>
                    </TabsContent>
                  </Tabs>
                </CardContent>
              </Card>

              <Card className="shrink-0">
                <CardHeader className="py-3 px-4">
                  <CardTitle className="flex items-center justify-between text-base">
                    <span className="flex items-center gap-2">
                      <History className="h-4 w-4 text-neural-primary" />
                      История запросов
                    </span>
                    {recentDialogs.length > 0 && (
                      <Badge variant="secondary" className="text-[10px]">
                        {recentDialogs.length}
                      </Badge>
                    )}
                  </CardTitle>
                </CardHeader>
                <CardContent className="px-4 pb-3 pt-0">
                  {recentDialogs.length === 0 ? (
                    <p className="text-xs text-muted-foreground">
                      История пока пуста. Отправьте первый запрос в чат.
                    </p>
                  ) : (
                    <div className="space-y-1.5">
                      {recentDialogs.slice(0, 5).map((item) => {
                        const isCurrent = item.session_id === activeSessionId;
                        const modeKey = item.chat_mode || "auto";
                        return (
                          <button
                            key={item.session_id}
                            type="button"
                            onClick={() =>
                              setExternalSelectSession({
                                id: item.session_id,
                                nonce: Date.now(),
                              })
                            }
                            className={cn(
                              "w-full text-left text-xs p-2 rounded flex items-center justify-between gap-2 transition-colors border",
                              isCurrent
                                ? "bg-neural-accent/10 border-neural-accent/50"
                                : "bg-muted/50 border-transparent hover:bg-muted"
                            )}
                          >
                            <div className="min-w-0 flex-1">
                              <p className="truncate font-medium">
                                {item.title || item.last_message || "Новый диалог"}
                              </p>
                            </div>
                            <div className="flex items-center gap-1.5 shrink-0">
                              <Badge variant="outline" className="text-[10px] px-1.5 py-0">
                                {MODE_BADGES[modeKey] || "Авто"}
                              </Badge>
                              <span className="text-[11px] text-muted-foreground whitespace-nowrap">
                                {formatRelativeTime(item.updated_at)}
                              </span>
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </CardContent>
              </Card>

              <Card className="shrink-0">
                <CardHeader className="py-3 px-4">
                  <CardTitle className="flex items-center gap-2 text-base">
                    <BookOpen className="h-4 w-4 text-neural-secondary" />
                    Ресурсы
                  </CardTitle>
                </CardHeader>
                <CardContent className="px-4 pb-3 pt-0 space-y-1.5">
                  <button
                    type="button"
                    onClick={handleOpenOstisRegistry}
                    className="w-full text-left text-xs p-2 rounded bg-muted/50 hover:bg-muted flex items-center justify-between transition-colors"
                  >
                    <span className="flex items-center gap-2 font-medium">
                      <Database className="h-3.5 w-3.5 text-emerald-500 shrink-0" />
                      База знаний OSTIS (SCs-кейсы)
                    </span>
                    <ArrowUpRight className="h-3.5 w-3.5 text-muted-foreground" />
                  </button>

                  <Link
                    to="/models"
                    className="text-xs p-2 rounded bg-muted/50 hover:bg-muted flex items-center justify-between transition-colors"
                  >
                    <span className="flex items-center gap-2">
                      <Layers className="h-3.5 w-3.5 text-neural-primary shrink-0" />
                      Каталог моделей (LLM / Embedding)
                    </span>
                    <ArrowUpRight className="h-3.5 w-3.5 text-muted-foreground" />
                  </Link>

                  <Link
                    to="/docs"
                    className="text-xs p-2 rounded bg-muted/50 hover:bg-muted flex items-center justify-between transition-colors"
                  >
                    <span className="flex items-center gap-2">
                      <BookOpen className="h-3.5 w-3.5 text-neural-accent shrink-0" />
                      Документация архитектуры
                    </span>
                    <ArrowUpRight className="h-3.5 w-3.5 text-muted-foreground" />
                  </Link>

                  <a
                    href="http://localhost:8000/docs"
                    target="_blank"
                    rel="noreferrer"
                    className="text-xs p-2 rounded bg-muted/50 hover:bg-muted flex items-center justify-between transition-colors"
                  >
                    <span className="flex items-center gap-2">
                      <ExternalLink className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
                      REST API (OpenAPI / Swagger)
                    </span>
                    <ExternalLink className="h-3 w-3 text-muted-foreground" />
                  </a>
                </CardContent>
              </Card>
            </aside>
          )}
        </div>
      </div>

      <Dialog open={ostisModalOpen} onOpenChange={setOstisModalOpen}>
        <DialogContent className="max-w-3xl max-h-[80vh] flex flex-col">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Database className="h-5 w-5 text-emerald-500" />
              Реестр проектных решений в базе знаний OSTIS
            </DialogTitle>
            <DialogDescription>
              Сохранённые SCs-спецификации и эпистемические статусы конфигураций RAG
            </DialogDescription>
          </DialogHeader>

          <div className="flex-1 overflow-y-auto space-y-3 pr-1">
            {isLoadingOstis ? (
              <div className="flex items-center justify-center py-10 text-sm text-muted-foreground gap-2">
                <Loader2 className="h-4 w-4 animate-spin" />
                Загрузка кейсов из OSTIS...
              </div>
            ) : ostisCases.length === 0 ? (
              <p className="text-sm text-muted-foreground py-8 text-center">
                В базе знаний OSTIS пока нет сохранённых кейсов проектирования.
              </p>
            ) : (
              ostisCases.map((item, idx) => (
                <div
                  key={item.reflection_id || item.project_id || idx}
                  className="rounded-lg border p-3 space-y-2 bg-muted/20"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="min-w-0">
                      <p className="text-sm font-semibold">
                        {item.category?.normalized_summary || item.project_id}
                      </p>
                      <p className="text-xs text-muted-foreground font-mono">
                        {item.sc_addr || item.project_id}
                      </p>
                    </div>
                    <div className="flex items-center gap-1.5">
                      {item.overall_epistemic_status && (
                        <Badge variant="secondary" className="text-[11px]">
                          {item.overall_epistemic_status}
                        </Badge>
                      )}
                      {item.scs_code && (
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          className="h-7 text-xs"
                          onClick={() => copyScs(String(item.scs_code))}
                        >
                          <Copy className="h-3 w-3 mr-1" />
                          SCs
                        </Button>
                      )}
                    </div>
                  </div>
                  {item.scs_code && (
                    <pre className="rounded bg-zinc-950 text-zinc-100 p-2 text-[11px] overflow-x-auto max-h-36">
                      {item.scs_code}
                    </pre>
                  )}
                </div>
              ))
            )}
          </div>
        </DialogContent>
      </Dialog>
    </MainLayout>
  );
};

export default Assistant;