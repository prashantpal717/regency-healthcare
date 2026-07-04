"use client";

/**
 * Shared admit wizard — the admission desk's core flow, reused by both the
 * IPD portal (`/ipd/admissions`) and Front Desk (`/frontdesk/admissions/admit`)
 * per docs/ipd-portal-design.md D5 ("shared AdmitWizard used by IPD
 * coordinators and Front Desk").
 *
 * Steps: patient → admission details + bed → attendant/consent → review.
 * Deposit/advance collection (billing) is a follow-up — the backend
 * admit-wizard orchestration (`ipd_admission_service.admit_patient`) does
 * not yet post one, so this wizard doesn't promise a step it can't fulfil.
 */

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Search, UserRound } from "lucide-react";

import {
  frontDeskApi, ipdPortalApi, billingPortalApi,
  type ApiError, type FrontDeskPatient, type IpdAdmission, type IpdBed,
} from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { toast } from "@/lib/hooks/useToast";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { BedBoard } from "@/components/ipd/BedBoard";
import { cn } from "@/lib/utils";

interface AdmitWizardProps {
  trigger: React.ReactNode;
  hospitalId?: string;
  /** Pre-selects a patient and closes an admission request once admitted. */
  admissionRequestId?: string;
  prefillPatientId?: string;
  prefillPatientName?: string;
  onAdmitted?: (admission: IpdAdmission) => void;
}

const STEPS = ["patient", "details", "attendant", "review"] as const;
type Step = (typeof STEPS)[number];

export function AdmitWizard({
  trigger, hospitalId, admissionRequestId, prefillPatientId, prefillPatientName, onAdmitted,
}: AdmitWizardProps) {
  const { t } = useI18n();
  const w = t.ipd.wizard;
  const qc = useQueryClient();

  const [open, setOpen] = useState(false);
  const [step, setStep] = useState<Step>(prefillPatientId ? "details" : "patient");

  const [patient, setPatient] = useState<FrontDeskPatient | null>(
    prefillPatientId ? { id: prefillPatientId, name: prefillPatientName ?? "", phone: null, age: null, gender: null } : null,
  );
  const [pq, setPq] = useState("");
  const { data: patientResults = [], isFetching: searching } = useQuery({
    queryKey: ["ipd", "admit", "patient-search", pq.trim()],
    queryFn: () => frontDeskApi.searchPatients(pq.trim()),
    enabled: !patient && pq.trim().length >= 2,
    staleTime: 10_000,
  });

  const [admissionType, setAdmissionType] = useState("planned");
  const [admissionSource, setAdmissionSource] = useState("opd");
  const [payerMode, setPayerMode] = useState("self_pay");
  const [diagnosis, setDiagnosis] = useState("");
  const [expectedDischarge, setExpectedDischarge] = useState("");
  const [selectedBed, setSelectedBed] = useState<{ bed: IpdBed; wardName: string } | null>(null);

  const [attendantName, setAttendantName] = useState("");
  const [attendantRelation, setAttendantRelation] = useState("");
  const [attendantPhone, setAttendantPhone] = useState("");
  const [attendantWhatsapp, setAttendantWhatsapp] = useState(false);
  const [consent, setConsent] = useState(false);

  // TPA pre-auth (D4) — only relevant when payerMode is insurance/tpa_cashless.
  const isTpaPayer = payerMode === "insurance" || payerMode === "tpa_cashless";
  const [payerId, setPayerId] = useState("");
  const [policyNo, setPolicyNo] = useState("");
  const [memberId, setMemberId] = useState("");
  const [sumInsured, setSumInsured] = useState("");
  const [estimatedCost, setEstimatedCost] = useState("");
  const [preauthNo, setPreauthNo] = useState("");
  const [approvedAmount, setApprovedAmount] = useState("");
  const [validUntil, setValidUntil] = useState("");

  const { data: payers = [] } = useQuery({
    queryKey: ["ipd", "admit", "payers"],
    queryFn: () => billingPortalApi.listPayers(),
    enabled: isTpaPayer,
    staleTime: 5 * 60_000,
  });

  function reset() {
    setStep(prefillPatientId ? "details" : "patient");
    if (!prefillPatientId) setPatient(null);
    setPq(""); setAdmissionType("planned"); setAdmissionSource("opd"); setPayerMode("self_pay");
    setDiagnosis(""); setExpectedDischarge(""); setSelectedBed(null);
    setAttendantName(""); setAttendantRelation(""); setAttendantPhone("");
    setAttendantWhatsapp(false); setConsent(false);
    setPayerId(""); setPolicyNo(""); setMemberId(""); setSumInsured("");
    setEstimatedCost(""); setPreauthNo(""); setApprovedAmount(""); setValidUntil("");
  }

  const admit = useMutation({
    mutationFn: async () => {
      if (!patient) throw new Error("no-patient");
      const attendant =
        attendantName.trim() && attendantRelation.trim() && attendantPhone.trim()
          ? {
              name: attendantName.trim(), relation: attendantRelation.trim(),
              phone: attendantPhone.trim(), whatsapp_opt_in: attendantWhatsapp,
            }
          : undefined;

      // A pre-auth claim always needs a billing account to attach to — open
      // one against the chosen payer before admitting (D4).
      let billingAccountId: string | undefined;
      if (isTpaPayer && payerId) {
        const account = await billingPortalApi.openIpd({
          patient_id: patient.id, hospital_id: hospitalId, payer_id: payerId,
        });
        billingAccountId = account.account_id;
      }

      return ipdPortalApi.admit({
        patient_id: patient.id,
        bed_id: selectedBed?.bed.id,
        hospital_id: hospitalId,
        billing_account_id: billingAccountId,
        admission_diagnosis: diagnosis.trim() || undefined,
        admission_type: admissionType,
        admission_source: admissionSource,
        payer_mode: payerMode,
        expected_discharge_at: expectedDischarge ? new Date(expectedDischarge).toISOString() : undefined,
        attendant,
        admission_request_id: admissionRequestId,
        capture_consent: consent,
        preauth: billingAccountId && payerId
          ? {
              payer_id: payerId,
              policy_no: policyNo.trim() || undefined,
              member_id: memberId.trim() || undefined,
              sum_insured_paise: sumInsured ? Math.round(Number(sumInsured) * 100) : undefined,
              estimated_cost_paise: estimatedCost ? Math.round(Number(estimatedCost) * 100) : 0,
              preauth_no: preauthNo.trim() || undefined,
              approved_amount_paise: approvedAmount ? Math.round(Number(approvedAmount) * 100) : undefined,
              valid_until: validUntil || undefined,
            }
          : undefined,
      });
    },
    onSuccess: (admission) => {
      toast({ title: w.success, description: `${admission.admission_no ?? admission.id}` });
      qc.invalidateQueries({ queryKey: ["ipd"] });
      onAdmitted?.(admission);
      setOpen(false);
      reset();
    },
    onError: (e: unknown) => {
      toast({ title: t.ipd.common.error, description: (e as ApiError)?.message, variant: "destructive" });
    },
  });

  const stepIdx = STEPS.indexOf(step);
  const canNextFromPatient = !!patient;
  const canNextFromDetails = !!selectedBed;
  const canSubmit = !!patient;

  return (
    <Dialog
      open={open}
      onOpenChange={(v) => {
        setOpen(v);
        if (!v) reset();
      }}
    >
      <DialogTrigger asChild>{trigger}</DialogTrigger>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>{w.title}</DialogTitle>
        </DialogHeader>

        {/* Step indicator */}
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          {STEPS.map((s, i) => (
            <div key={s} className="flex items-center gap-2">
              <span
                className={cn(
                  "flex h-6 w-6 items-center justify-center rounded-full border font-medium",
                  i <= stepIdx && "border-fuchsia-500 bg-fuchsia-500 text-white",
                )}
              >
                {i + 1}
              </span>
              {i < STEPS.length - 1 && <span className="h-px w-6 bg-border" />}
            </div>
          ))}
        </div>

        <div className="max-h-[60vh] overflow-y-auto py-2">
          {step === "patient" && (
            <div className="space-y-3">
              {patient ? (
                <div className="flex items-center justify-between rounded-md border p-3">
                  <div className="flex items-center gap-2">
                    <UserRound className="h-4 w-4 text-muted-foreground" />
                    <div>
                      <p className="text-sm font-medium">{patient.name}</p>
                      <p className="text-xs text-muted-foreground">
                        {patient.phone ?? "—"} {patient.age ? `· ${patient.age}y` : ""}
                      </p>
                    </div>
                  </div>
                  <Button variant="ghost" size="sm" onClick={() => setPatient(null)}>
                    {w.changePatient}
                  </Button>
                </div>
              ) : (
                <>
                  <div className="relative">
                    <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
                    <Input
                      className="pl-8"
                      placeholder={w.searchPatient}
                      value={pq}
                      onChange={(e) => setPq(e.target.value)}
                    />
                  </div>
                  {searching && <p className="text-xs text-muted-foreground">{t.ipd.common.loading}</p>}
                  <div className="space-y-1">
                    {patientResults.map((p) => (
                      <button
                        key={p.id}
                        type="button"
                        onClick={() => setPatient(p)}
                        className="flex w-full items-center justify-between rounded-md border p-2 text-left text-sm hover:bg-muted"
                      >
                        <span>{p.name}</span>
                        <span className="text-xs text-muted-foreground">{p.phone ?? "—"}</span>
                      </button>
                    ))}
                  </div>
                </>
              )}
            </div>
          )}

          {step === "details" && (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-sm font-medium">{w.admissionType}</label>
                  <Select value={admissionType} onValueChange={setAdmissionType}>
                    <SelectTrigger><SelectValue /></SelectTrigger>
                    <SelectContent>
                      {(["emergency", "planned", "transfer_in"] as const).map((v) => (
                        <SelectItem key={v} value={v}>{w.admissionTypeOptions[v]}</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div>
                  <label className="text-sm font-medium">{w.admissionSource}</label>
                  <Select value={admissionSource} onValueChange={setAdmissionSource}>
                    <SelectTrigger><SelectValue /></SelectTrigger>
                    <SelectContent>
                      {(["opd", "er", "referral", "direct"] as const).map((v) => (
                        <SelectItem key={v} value={v}>{w.admissionSourceOptions[v]}</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div>
                  <label className="text-sm font-medium">{w.payerMode}</label>
                  <Select value={payerMode} onValueChange={setPayerMode}>
                    <SelectTrigger><SelectValue /></SelectTrigger>
                    <SelectContent>
                      {(["self_pay", "insurance", "tpa_cashless", "corporate", "government"] as const).map((v) => (
                        <SelectItem key={v} value={v}>{w.payerModeOptions[v]}</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div>
                  <label className="text-sm font-medium">{w.expectedDischarge}</label>
                  <Input
                    type="date"
                    value={expectedDischarge}
                    onChange={(e) => setExpectedDischarge(e.target.value)}
                  />
                </div>
              </div>
              <div>
                <label className="text-sm font-medium">{w.diagnosis}</label>
                <Textarea
                  placeholder={w.diagnosisPlaceholder}
                  value={diagnosis}
                  onChange={(e) => setDiagnosis(e.target.value)}
                  rows={2}
                />
              </div>
              <div>
                <label className="mb-2 block text-sm font-medium">{w.selectBed}</label>
                <BedBoard
                  hospitalId={hospitalId}
                  selectableStatuses={["vacant"]}
                  selectedBedId={selectedBed?.bed.id}
                  onSelectBed={(bed, wardName) => setSelectedBed({ bed, wardName })}
                />
              </div>

              {isTpaPayer && (
                <div className="space-y-3 rounded-md border border-fuchsia-200 bg-fuchsia-50/50 p-3">
                  <p className="text-sm font-medium text-fuchsia-800">{w.preauth.title}</p>
                  <div className="grid grid-cols-2 gap-3">
                    <div className="col-span-2">
                      <label className="text-sm font-medium">{w.preauth.payer}</label>
                      <Select value={payerId} onValueChange={setPayerId}>
                        <SelectTrigger><SelectValue placeholder={w.preauth.payer} /></SelectTrigger>
                        <SelectContent>
                          {payers.map((p) => (
                            <SelectItem key={p.id} value={p.id}>{p.name}</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                    <div>
                      <label className="text-sm font-medium">{w.preauth.policyNo}</label>
                      <Input value={policyNo} onChange={(e) => setPolicyNo(e.target.value)} />
                    </div>
                    <div>
                      <label className="text-sm font-medium">{w.preauth.memberId}</label>
                      <Input value={memberId} onChange={(e) => setMemberId(e.target.value)} />
                    </div>
                    <div>
                      <label className="text-sm font-medium">{w.preauth.sumInsured}</label>
                      <Input type="number" value={sumInsured} onChange={(e) => setSumInsured(e.target.value)} />
                    </div>
                    <div>
                      <label className="text-sm font-medium">{w.preauth.estimatedCost}</label>
                      <Input type="number" value={estimatedCost} onChange={(e) => setEstimatedCost(e.target.value)} />
                    </div>
                    <div>
                      <label className="text-sm font-medium">{w.preauth.preauthNo}</label>
                      <Input value={preauthNo} onChange={(e) => setPreauthNo(e.target.value)} />
                    </div>
                    <div>
                      <label className="text-sm font-medium">{w.preauth.approvedAmount}</label>
                      <Input type="number" value={approvedAmount} onChange={(e) => setApprovedAmount(e.target.value)} />
                    </div>
                    <div className="col-span-2">
                      <label className="text-sm font-medium">{w.preauth.validUntil}</label>
                      <Input type="date" value={validUntil} onChange={(e) => setValidUntil(e.target.value)} />
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

          {step === "attendant" && (
            <div className="space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-sm font-medium">{w.attendantName}</label>
                  <Input value={attendantName} onChange={(e) => setAttendantName(e.target.value)} />
                </div>
                <div>
                  <label className="text-sm font-medium">{w.attendantRelation}</label>
                  <Input value={attendantRelation} onChange={(e) => setAttendantRelation(e.target.value)} />
                </div>
                <div className="col-span-2">
                  <label className="text-sm font-medium">{w.attendantPhone}</label>
                  <Input value={attendantPhone} onChange={(e) => setAttendantPhone(e.target.value)} />
                </div>
              </div>
              <label className="flex items-start gap-2 text-sm">
                <input
                  type="checkbox"
                  className="mt-1"
                  checked={attendantWhatsapp}
                  onChange={(e) => setAttendantWhatsapp(e.target.checked)}
                />
                {w.attendantWhatsappOptIn}
              </label>
              <label className="flex items-start gap-2 text-sm">
                <input
                  type="checkbox"
                  className="mt-1"
                  checked={consent}
                  onChange={(e) => setConsent(e.target.checked)}
                />
                {w.consentLabel}
              </label>
            </div>
          )}

          {step === "review" && (
            <div className="space-y-2 text-sm">
              <p><span className="text-muted-foreground">{w.stepPatient}:</span> {patient?.name}</p>
              <p><span className="text-muted-foreground">{w.admissionType}:</span> {w.admissionTypeOptions[admissionType as keyof typeof w.admissionTypeOptions]}</p>
              <p><span className="text-muted-foreground">{w.payerMode}:</span> {w.payerModeOptions[payerMode as keyof typeof w.payerModeOptions]}</p>
              <p><span className="text-muted-foreground">{w.selectBed}:</span> {selectedBed ? `${selectedBed.bed.bed_number} (${selectedBed.wardName})` : t.ipd.common.none}</p>
              <p><span className="text-muted-foreground">{w.diagnosis}:</span> {diagnosis || t.ipd.common.none}</p>
              {attendantName && (
                <p><span className="text-muted-foreground">{w.attendantName}:</span> {attendantName} ({attendantRelation})</p>
              )}
              {isTpaPayer && payerId && (
                <p>
                  <span className="text-muted-foreground">{w.preauth.title}:</span>{" "}
                  {payers.find((p) => p.id === payerId)?.name ?? payerId}
                  {preauthNo ? ` · ${preauthNo}` : ""}
                </p>
              )}
              {consent && (
                <p className="flex items-center gap-1 text-emerald-600">
                  <CheckCircle2 className="h-4 w-4" /> {w.consentLabel}
                </p>
              )}
            </div>
          )}
        </div>

        <div className="flex items-center justify-between border-t pt-3">
          <Button
            variant="outline"
            disabled={stepIdx === 0}
            onClick={() => setStep(STEPS[stepIdx - 1])}
          >
            {t.ipd.common.back}
          </Button>
          {step !== "review" ? (
            <Button
              disabled={(step === "patient" && !canNextFromPatient) || (step === "details" && !canNextFromDetails)}
              onClick={() => setStep(STEPS[stepIdx + 1])}
            >
              {t.ipd.common.confirm}
            </Button>
          ) : (
            <Button disabled={!canSubmit || admit.isPending} onClick={() => admit.mutate()}>
              {admit.isPending ? w.submitting : w.submit}
            </Button>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
