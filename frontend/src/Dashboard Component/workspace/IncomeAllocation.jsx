import { useAppContext } from '../context/dashboardContext';
import RecordList from './RecordList';
import { useCallback, useEffect, useState } from 'react';
import {
  Alert, Button, Dialog, DialogActions, DialogContent,
  DialogTitle, MenuItem, Stack, TextField,
} from '@mui/material';
import { Add, DeleteOutlined, EditOutlined } from '@mui/icons-material';
import { apiService } from '../../services/api';
import { money } from './ledger';
import EmptyState from '../components/common/EmptyState';
import LoadingIndicator from '../components/common/LoadingIndicator';
import { expenseCategories as budgetCategories } from '../utils/categoryOptions';

// Checkpoint 3.1: Income allocation. Templates split an income by
// fixed amounts / percentages into pockets, goals, budgets, spending.
// Applying creates a DRAFT; only Approve moves reservations/contributions.
const DESTINATION_KINDS = [
  ['pocket', 'Savings pocket'],
  ['goal', 'Saving goal'],
  ['budget', 'Budget category'],
  ['spending', 'Spending (remainder)'],
];

function emptyLine() {
  return { destinationKind: 'spending', pocketId: '', goalId: '', budgetCategory: '', mode: 'percent', value: '' };
}

export default function IncomeAllocation() {
  const { revision } = useAppContext();
  const [accounts, setAccounts] = useState([]);
  const [incomes, setIncomes] = useState([]);
  const [pockets, setPockets] = useState([]);
  const [goals, setGoals] = useState([]);
  const [templates, setTemplates] = useState([]);
  const [allocations, setAllocations] = useState([]);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [mode, setMode] = useState(''); // template | allocate
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState(null);

  const load = useCallback(async active => {
    try {
      const [accountsData, incomeData, pocketData, goalData, templateData, allocationData] = await Promise.all([
        apiService.get('/accounts'),
        apiService.collection('/get-user-income', 'recentIncome'),
        apiService.get('/savings-pockets'),
        apiService.savingGoal.getAll(),
        apiService.collection('/allocation-templates', 'templates'),
        apiService.collection('/income-allocations', 'allocations'),
      ]);
      if (!active()) return;
      setAccounts(accountsData.accounts || []);
      setIncomes(incomeData.recentIncome || []);
      setPockets(pocketData.pockets || []);
      setGoals(goalData.saving_goals || []);
      setTemplates(templateData.templates || []);
      setAllocations(allocationData.allocations || []);
      setError('');
    } catch (loadError) {
      if (!active()) return;
      setError(loadError.message);
    } finally {
      if (active()) setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    load(() => active);
    return () => { active = false; };
  }, [load, revision]);

  const openTemplate = template => {
    setMessage('');
    setForm(template
      ? { id: template.id, name: template.name, lines: template.rules.map(rule => ({
        destinationKind: rule.destinationKind, pocketId: rule.pocketId ?? '', goalId: rule.goalId ?? '',
        budgetCategory: rule.budgetCategory ?? '', mode: rule.mode, value: String(rule.value),
      })) }
      : { name: '', lines: [emptyLine()] });
    setMode('template');
  };

  const openAllocate = income => {
    setMessage('');
    setForm({ incomeId: income.id, incomeAmount: income.amount, templateId: '', lines: [emptyLine()] });
    setPreview(null);
    setMode('allocate');
  };

  const setLine = (index, field, value) => {
    setForm(old => ({
      ...old,
      lines: old.lines.map((line, i) => (i === index ? { ...line, [field]: value } : line)),
    }));
  };

  const linePayload = line => ({
    destinationKind: line.destinationKind,
    ...(line.destinationKind === 'pocket' ? { pocketId: Number(line.pocketId) } : {}),
    ...(line.destinationKind === 'goal' ? { goalId: Number(line.goalId) } : {}),
    ...(line.destinationKind === 'budget' ? { budgetCategory: line.budgetCategory || '' } : {}),
    mode: line.mode,
    value: String(line.value),
  });

  const requestPreview = async () => {
    setBusy(true);
    setMessage('');
    try {
      const body = form.templateId
        ? { incomeId: Number(form.incomeId), templateId: Number(form.templateId) }
        : { incomeId: Number(form.incomeId), lines: form.lines.map(linePayload) };
      setPreview(await apiService.post('/income-allocations/preview', body));
    } catch (previewError) {
      setMessage(previewError.message);
    } finally {
      setBusy(false);
    }
  };

  const save = async event => {
    event.preventDefault();
    setBusy(true);
    setMessage('');
    try {
      if (mode === 'template') {
        const body = { name: form.name, lines: form.lines.map(linePayload) };
        if (form.id) await apiService.put(`/allocation-templates/${form.id}`, body);
        else await apiService.post('/allocation-templates', body);
      } else {
        const body = form.templateId
          ? { incomeId: Number(form.incomeId), templateId: Number(form.templateId) }
          : { incomeId: Number(form.incomeId), lines: form.lines.map(linePayload) };
        await apiService.post('/income-allocations', body);
      }
      setMode('');
      setPreview(null);
    } catch (saveError) {
      setMessage(saveError.message);
    } finally {
      setBusy(false);
    }
  };

  const act = async (allocation, action) => {
    setMessage('');
    try {
      if (action === 'delete') await apiService.delete(`/income-allocations/${allocation.id}`);
      else await apiService.post(`/income-allocations/${allocation.id}/${action}`, {});
    } catch (actError) {
      setMessage(actError.message);
    }
  };

  const deleteTemplate = async template => {
    setMessage('');
    try {
      await apiService.delete(`/allocation-templates/${template.id}`);
    } catch (deleteError) {
      setMessage(deleteError.message);
    }
  };

  const incomeLabel = income => `${income.source} · ${money.format(income.amount)} · ${income.date}`;
  const pocketsForIncome = incomeId => {
    const income = incomes.find(item => item.id === Number(incomeId));
    return income?.accountId ? pockets.filter(pocket => pocket.accountId === income.accountId) : pockets;
  };

  const renderLineEditor = (line, index, incomeId) => <Stack key={index} direction="row" spacing={1} sx={{ alignItems: 'flex-start', flexWrap: 'wrap' }}>
    <TextField select label="Destination" value={line.destinationKind} onChange={e => setLine(index, 'destinationKind', e.target.value)} sx={{ minWidth: 160 }}>
      {DESTINATION_KINDS.map(([value, label]) => <MenuItem key={value} value={value}>{label}</MenuItem>)}
    </TextField>
    {line.destinationKind === 'pocket' && <TextField select required label="Pocket" value={line.pocketId} onChange={e => setLine(index, 'pocketId', e.target.value)} sx={{ minWidth: 180 }}>
      {pocketsForIncome(incomeId).map(pocket => <MenuItem key={pocket.id} value={pocket.id}>{pocket.name}</MenuItem>)}
    </TextField>}
    {line.destinationKind === 'goal' && <TextField select required label="Saving goal" value={line.goalId} onChange={e => setLine(index, 'goalId', e.target.value)} sx={{ minWidth: 180 }}>
      {goals.map(goal => <MenuItem key={goal.id} value={goal.id}>{goal.title}</MenuItem>)}
    </TextField>}
    {line.destinationKind === 'budget' && <TextField select label="Budget category" value={line.budgetCategory} onChange={e => setLine(index, 'budgetCategory', e.target.value)} sx={{ minWidth: 180 }}>
      <MenuItem value="">Total budget</MenuItem>
      {budgetCategories.map(category => <MenuItem key={category} value={category}>{category}</MenuItem>)}
    </TextField>}
    <TextField select label="Mode" value={line.mode} onChange={e => setLine(index, 'mode', e.target.value)}>
      <MenuItem value="fixed">Fixed amount</MenuItem>
      <MenuItem value="percent">Percentage</MenuItem>
    </TextField>
    <TextField required label={line.mode === 'percent' ? 'Percent (%)' : 'Amount (₹)'} type="number"
      inputProps={{ min: '0.01', step: '0.01', max: line.mode === 'percent' ? 100 : undefined }}
      value={line.value} onChange={e => setLine(index, 'value', e.target.value)} sx={{ width: 140 }} />
    <Button color="error" disabled={form.lines.length <= 1} onClick={() => setForm(old => ({ ...old, lines: old.lines.filter((_, i) => i !== index) }))}>
      <DeleteOutlined />
    </Button>
  </Stack>;

  return <>
    <header className="ledger-heading">
      <div><h1>Income allocation</h1><p>Split each income with reusable templates or one-off lines. Nothing moves until you approve a draft.</p></div>
      <div className="ledger-controls">
        <Button startIcon={<Add />} variant="contained" onClick={() => openTemplate(null)}>New template</Button>
      </div>
    </header>
    {message && <Alert severity="error" sx={{ mb: 2 }}>{message}</Alert>}
    {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
    {loading ? <LoadingIndicator label="Loading allocations…" /> : <>
      <section className="ledger-panel">
        <h2>Income</h2>
        {!incomes.length && <EmptyState message="No income yet. Add income first, then allocate it here." />}
        <RecordList rows={incomes} label='income' text={i => [i.source, accounts.find(a => a.id === i.accountId)?.name]} date={i => i.date} amount={i => i.amount}>{page => page.map(income => <div className="ledger-row" key={income.id}>
          <span><strong>{income.source}</strong><small>{money.format(income.amount)} · {income.date}{income.accountId ? ` · ${accounts.find(a => a.id === income.accountId)?.name || 'Account'}` : ''}</small></span>
          <Button size="small" onClick={() => openAllocate(income)}>Allocate</Button>
        </div>)}</RecordList>
      </section>

      <section className="ledger-panel">
        <h2>Allocation templates</h2>
        {!templates.length && <EmptyState message="No templates yet. Create one to split future income in one click." />}
        <RecordList rows={templates} label='templates' text={t => [t.name, ...t.rules.map(r => r.destinationKind)]}>{page => page.map(template => <div className="ledger-row" key={template.id}>
          <span><strong>{template.name}</strong><small>{template.rules.map(rule => `${rule.destinationKind} ${rule.mode === 'percent' ? `${rule.value}%` : money.format(rule.value)}`).join(' · ')}</small></span>
          <Button size="small" startIcon={<EditOutlined />} onClick={() => openTemplate(template)}>Edit</Button>
          <Button size="small" color="error" onClick={() => deleteTemplate(template)}>Delete</Button>
        </div>)}</RecordList>
      </section>

      <section className="ledger-panel">
        <h2>Allocation plans</h2>
        {!allocations.length && <EmptyState message="No allocations yet. Allocate an income above to create a draft plan." />}
        <RecordList rows={allocations} label='plans' text={a => [incomes.find(i => i.id === a.incomeId)?.source, a.templateName, a.status]} group={a => a.status} filterLabel="Plan status" amount={a => a.totalAmount}>{page => page.map(allocation => <div className="ledger-row" key={allocation.id}>
          <span><strong>{incomes.find(i => i.id === allocation.incomeId)?.source || `Income #${allocation.incomeId}`}{allocation.templateName ? ` · ${allocation.templateName}` : ''}</strong>
            <small>{allocation.status} · Total {money.format(allocation.totalAmount)} · Allocated {money.format(allocation.allocatedAmount)} · Remaining {money.format(allocation.unallocatedAmount)}</small></span>
          {allocation.status === 'draft' && <>
            <Button size="small" variant="contained" onClick={() => act(allocation, 'approve')}>Approve</Button>
            <Button size="small" onClick={() => act(allocation, 'reject')}>Reject</Button>
            <Button size="small" color="error" onClick={() => act(allocation, 'delete')}>Delete</Button>
          </>}
        </div>)}</RecordList>
      </section>
    </>}

    <Dialog open={Boolean(mode)} onClose={() => !busy && setMode('')} fullWidth maxWidth="sm">
      <form onSubmit={save}>
        <DialogTitle>{mode === 'template' ? (form?.id ? 'Edit allocation template' : 'New allocation template') : 'Allocate income'}</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            {message && <Alert severity="error">{message}</Alert>}
            {mode === 'template' && <TextField required autoFocus label="Template name" value={form.name}
              onChange={e => setForm(old => ({ ...old, name: e.target.value }))} inputProps={{ maxLength: 80 }} />}
            {mode === 'allocate' && <>
              <TextField select required label="Income" value={form.incomeId} onChange={e => {
                const income = incomes.find(item => item.id === Number(e.target.value));
                setForm(old => ({ ...old, incomeId: e.target.value, incomeAmount: income?.amount ?? '' }));
                setPreview(null);
              }}>
                {incomes.map(income => <MenuItem key={income.id} value={income.id}>{incomeLabel(income)}</MenuItem>)}
              </TextField>
              <TextField select label="Template (optional)" value={form.templateId} onChange={e => { setForm(old => ({ ...old, templateId: e.target.value })); setPreview(null); }}>
                <MenuItem value="">Manual lines</MenuItem>
                {templates.map(template => <MenuItem key={template.id} value={template.id}>{template.name}</MenuItem>)}
              </TextField>
              {!form.templateId && <Button startIcon={<Add />} onClick={() => setForm(old => ({ ...old, lines: [...old.lines, emptyLine()] }))}>Add line</Button>}
              <Button variant="outlined" disabled={busy} onClick={requestPreview}>Preview split</Button>
            </>}
            {form && !form.templateId && form.lines.map((line, index) => renderLineEditor(line, index, form.incomeId))}
            {preview && <Alert severity="info">
              Allocated {money.format(preview.allocatedAmount)} of {money.format(preview.incomeAmount)}
              {' '}— remaining {money.format(preview.unallocatedAmount)}. Saving creates a draft; nothing moves until approved.
            </Alert>}
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setMode('')} disabled={busy}>Cancel</Button>
          <Button type="submit" variant="contained" disabled={busy}>{busy ? 'Saving…' : (mode === 'template' ? 'Save template' : 'Create draft')}</Button>
        </DialogActions>
      </form>
    </Dialog>
  </>;
}
