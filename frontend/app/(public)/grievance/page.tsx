"use client";

import { useState, useId } from "react";
import { MessageSquare, CheckCircle, Loader2, Mail, User, FileText } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { grievanceApi, type GrievanceRequest } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { cn } from "@/lib/utils";

interface FormState {
  name: string;
  email: string;
  subject: string;
  description: string;
}

const EMPTY: FormState = { name: "", email: "", subject: "", description: "" };

export default function GrievancePage() {
  const { t, isHindi } = useI18n();
  const nameId = useId();
  const emailId = useId();
  const subjectId = useId();
  const descId = useId();

  const [form, setForm] = useState<FormState>(EMPTY);
  const [errors, setErrors] = useState<Partial<FormState>>({});
  const [loading, setLoading] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [serverError, setServerError] = useState("");

  function set(field: keyof FormState) {
    return (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
      setForm((prev) => ({ ...prev, [field]: e.target.value }));
      setErrors((prev) => ({ ...prev, [field]: "" }));
    };
  }

  function validate(): boolean {
    const errs: Partial<FormState> = {};
    if (!form.name.trim()) errs.name = "Name is required.";
    if (!form.email.trim()) errs.email = "Email is required.";
    else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email))
      errs.email = "Enter a valid email address.";
    if (!form.subject.trim()) errs.subject = "Subject is required.";
    if (!form.description.trim()) errs.description = "Description is required.";
    else if (form.description.trim().length < 30)
      errs.description = "Please describe your concern in at least 30 characters.";
    setErrors(errs);
    return Object.keys(errs).length === 0;
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!validate()) return;
    setLoading(true);
    setServerError("");
    try {
      await grievanceApi.submit(form as GrievanceRequest);
      setSubmitted(true);
      setForm(EMPTY);
    } catch {
      setServerError(t.errors.network);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="max-w-2xl mx-auto px-4 sm:px-6 py-12">
      {/* Header */}
      <div className="text-center mb-10">
        <div className="h-14 w-14 rounded-full bg-primary/10 flex items-center justify-center mx-auto mb-4">
          <MessageSquare className="h-7 w-7 text-primary" aria-hidden />
        </div>
        <h1 className={cn("text-3xl font-bold mb-2", isHindi && "font-hindi")}>
          {t.grievance.title}
        </h1>
        <p className={cn("text-muted-foreground", isHindi && "font-hindi")}>
          {t.grievance.subtitle}
        </p>
      </div>

      {submitted ? (
        /* Success state */
        <Card className="border-green-200 bg-green-50">
          <CardContent className="py-10 flex flex-col items-center text-center gap-4">
            <div className="h-16 w-16 rounded-full bg-green-100 flex items-center justify-center">
              <CheckCircle className="h-8 w-8 text-green-600" aria-hidden />
            </div>
            <div>
              <h2 className="text-xl font-semibold text-green-900">
                Grievance Submitted!
              </h2>
              <p className={cn("text-green-800 mt-1", isHindi && "font-hindi")}>
                {t.grievance.success}
              </p>
            </div>
            <Button
              variant="outline"
              className="border-green-300 text-green-800 hover:bg-green-100"
              onClick={() => setSubmitted(false)}
            >
              Submit another
            </Button>
          </CardContent>
        </Card>
      ) : (
        <Card>
          <CardHeader className="pb-4">
            <CardTitle className="text-lg">{t.grievance.title}</CardTitle>
            <CardDescription>{t.grievance.subtitle}</CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} className="space-y-5" noValidate>
              {/* Name + Email row */}
              <div className="grid sm:grid-cols-2 gap-4">
                <div className="space-y-1.5">
                  <label htmlFor={nameId} className="text-sm font-medium flex items-center gap-1.5">
                    <User className="h-3.5 w-3.5 text-muted-foreground" aria-hidden />
                    {t.grievance.name}
                  </label>
                  <Input
                    id={nameId}
                    value={form.name}
                    onChange={set("name")}
                    placeholder="Your full name"
                    autoComplete="name"
                    aria-invalid={!!errors.name}
                    aria-describedby={errors.name ? `${nameId}-err` : undefined}
                  />
                  {errors.name && (
                    <p id={`${nameId}-err`} className="text-xs text-destructive" role="alert">
                      {errors.name}
                    </p>
                  )}
                </div>

                <div className="space-y-1.5">
                  <label htmlFor={emailId} className="text-sm font-medium flex items-center gap-1.5">
                    <Mail className="h-3.5 w-3.5 text-muted-foreground" aria-hidden />
                    {t.grievance.email}
                  </label>
                  <Input
                    id={emailId}
                    type="email"
                    value={form.email}
                    onChange={set("email")}
                    placeholder="you@example.com"
                    autoComplete="email"
                    aria-invalid={!!errors.email}
                    aria-describedby={errors.email ? `${emailId}-err` : undefined}
                  />
                  {errors.email && (
                    <p id={`${emailId}-err`} className="text-xs text-destructive" role="alert">
                      {errors.email}
                    </p>
                  )}
                </div>
              </div>

              {/* Subject */}
              <div className="space-y-1.5">
                <label htmlFor={subjectId} className="text-sm font-medium flex items-center gap-1.5">
                  <FileText className="h-3.5 w-3.5 text-muted-foreground" aria-hidden />
                  {t.grievance.subject}
                </label>
                <Input
                  id={subjectId}
                  value={form.subject}
                  onChange={set("subject")}
                  placeholder="Brief subject of your concern"
                  aria-invalid={!!errors.subject}
                  aria-describedby={errors.subject ? `${subjectId}-err` : undefined}
                />
                {errors.subject && (
                  <p id={`${subjectId}-err`} className="text-xs text-destructive" role="alert">
                    {errors.subject}
                  </p>
                )}
              </div>

              {/* Description */}
              <div className="space-y-1.5">
                <label htmlFor={descId} className="text-sm font-medium">
                  {t.grievance.description}
                </label>
                <Textarea
                  id={descId}
                  value={form.description}
                  onChange={set("description")}
                  placeholder={t.grievance.descriptionPlaceholder}
                  rows={5}
                  className="resize-none"
                  aria-invalid={!!errors.description}
                  aria-describedby={errors.description ? `${descId}-err` : undefined}
                />
                <div className="flex items-center justify-between">
                  {errors.description ? (
                    <p id={`${descId}-err`} className="text-xs text-destructive" role="alert">
                      {errors.description}
                    </p>
                  ) : (
                    <span />
                  )}
                  <span className={cn(
                    "text-xs tabular-nums",
                    form.description.length < 30 ? "text-muted-foreground" : "text-green-600"
                  )}>
                    {form.description.length} chars
                  </span>
                </div>
              </div>

              {serverError && (
                <p className="text-sm text-destructive" role="alert">{serverError}</p>
              )}

              <Button type="submit" className="w-full" size="lg" disabled={loading}>
                {loading && <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />}
                {t.grievance.submit}
              </Button>
            </form>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
