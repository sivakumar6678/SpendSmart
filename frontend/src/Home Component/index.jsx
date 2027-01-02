import { Button } from '@mui/material';
import { useEffect, useState } from 'react';
import { apiService } from '../services/api';
import { Link } from 'react-router-dom';
import { East, AccountBalanceWalletOutlined, PieChartOutline, SavingsOutlined } from '@mui/icons-material';
import Brand from '../Brand';
import SEO from '../components/SEO';
import './Home.css';

/* SEO: Schema.org structured data for the landing page so search engines
   can index the application's purpose, category and rating directly. */
const SEO_SCHEMA = {
  "@context": "https://schema.org",
  "@type": "WebApplication",
  "name": "SpendSmart",
  "description": "Personal finance tracking — accounts, budgets, goals, cards and loans.",
  "applicationCategory": "FinancialApplication",
  "operatingSystem": "Web",
  "author": { "@type": "Organization", "name": "SpendSmart" }
};

export default function HomeComponent() {
  const [signedIn, setSignedIn] = useState(false);
  useEffect(() => {
    let active = true;
    apiService.auth.session().then(() => { if (active) setSignedIn(true); })
      .catch(() => { if (active) setSignedIn(false); });
    return () => { active = false; };
  }, []);
  const FAQ_SCHEMA = {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    "mainEntity": [
      { "@type": "Question", "name": "Does SpendSmart connect to my bank?", "acceptedAnswer": { "@type": "Answer", "text": "No. Accounts organize manually entered records. SpendSmart does not move money or process payments." } },
      { "@type": "Question", "name": "Are recurring expenses recorded automatically?", "acceptedAnswer": { "@type": "Answer", "text": "No. You review each due entry and choose Record or Skip. Schedules can be paused and resumed." } },
      { "@type": "Question", "name": "Can I change a transaction later?", "acceptedAnswer": { "@type": "Answer", "text": "Yes. Existing income and expense entries can be edited or deleted, and totals update." } },
    ],
  };

  return <div className="spend-home">
    <SEO title="SpendSmart — Personal Finance, Budgeting and Savings" description="Track income and expenses, organize accounts, plan bills and budgets, and build savings goals with SpendSmart." keywords="expense tracker, personal finance, budgeting, savings goals, bill planner, account manager" schema={{ "@graph": [SEO_SCHEMA, FAQ_SCHEMA] }} />
    {/* SEO/A11y: skip-to-content link for keyboard users */}
    <a href="#main-content" className="spend-skip-link">Skip to main content</a>
    <header className="spend-home-nav">
      <Brand />
      <span className="spend-home-nav-caption">THE EVERYDAY MONEY COMPANION</span>
      <Button component={Link} to={signedIn ? '/dashboard' : '/login'} variant="outlined">{signedIn ? 'Dashboard' : 'Sign in'}</Button>
    </header>
    <main id="main-content">
      <div className="spend-home-hero">
        <div>
          <span className="spend-home-eyebrow">YOUR PERSONAL MONEY JOURNAL</span>
          <h1>Small spends.<br /><em>Big picture.</em></h1>
          <p>Track what you earn and spend, see what’s available across your accounts, and plan for the things you’re saving for.</p>
          <Button component={Link} to={signedIn ? '/dashboard' : '/login'} size="large" variant="contained" endIcon={<East />}>
            {signedIn ? 'Open dashboard' : 'Get started'}
          </Button>
          <div className="spend-note-deck" role="img" aria-label="Decorative deck of 10, 20, 50 and 100 rupee-inspired notes">
            {[10, 20, 50, 100].map(value => <div className={`spend-mini-note note-${value}`} key={value} aria-hidden="true">
              <span className="spend-mini-note-corner">₹{value}</span>
              <span className="spend-mini-note-symbol">₹</span>
              <span className="spend-mini-note-name">SPENDSMART</span>
              <strong>₹{value}</strong>
            </div>)}
          </div>
        </div>
        <div className="spend-home-preview">
          <div className="spend-preview-label"><span>THE MONTHLY EDIT</span><span>01 / OVERVIEW</span></div>
          <div className="spend-preview-balance"><AccountBalanceWalletOutlined /><span className="spend-note-watermark" aria-hidden="true">₹</span><p>Money left this month</p><strong>₹24,680</strong></div>
          <div className="spend-preview-rows">
            <div><span>Income received</span><strong>₹42,000</strong></div>
            <div><span>Expenses</span><strong>₹17,320</strong></div>
          </div>
          <small>ILLUSTRATIVE PREVIEW · YOUR NUMBERS, YOUR STORY</small>
        </div>
      </div>
      <section aria-labelledby="features-title">
        <div className="spend-home-section-title"><span id="features-title">A place for every rupee.</span><span>TRACK / UNDERSTAND / PLAN</span></div>
        <div className="spend-home-features">
          <section aria-labelledby="feature-01"><span className="spend-feature-number">01</span><AccountBalanceWalletOutlined /><h2 id="feature-01">Accounts and transfers</h2><p>Track cash, banks, wallets and savings together.</p></section>
          <section aria-labelledby="feature-02"><span className="spend-feature-number">02</span><PieChartOutline /><h2 id="feature-02">Monthly reports</h2><p>Review category totals and see how you paid.</p></section>
          <section aria-labelledby="feature-03"><span className="spend-feature-number">03</span><SavingsOutlined /><h2 id="feature-03">Budgets and savings</h2><p>Set spending limits and track progress toward your goals.</p></section>
        </div>
      </section>
      <section className="spend-how" aria-labelledby="how-title">
        <div><span className="spend-home-eyebrow">A SIMPLE DAILY HABIT</span><h2 id="how-title">From a small entry<br />to a clearer month.</h2><p>No complicated routine. Start with what you spent today.</p><a href="#home-questions">A few things to know ↗</a></div>
        <ol>
          <li><span>01</span><div><h3>Give your money a home</h3><p>Add your cash, bank or wallet accounts and their opening balances.</p></div></li>
          <li><span>02</span><div><h3>Capture the everyday</h3><p>Record income and expenses with a category, date and payment label.</p></div></li>
          <li><span>03</span><div><h3>Look back. Plan ahead.</h3><p>Review monthly reports, set budgets and work towards a saving goal.</p></div></li>
        </ol>
      </section>
      <section className="spend-toolkit" aria-labelledby="toolkit-title">
        <div className="spend-home-section-title"><h2 id="toolkit-title">More than a list of expenses.</h2><span>YOUR EVERYDAY TOOLKIT</span></div>
        <div className="spend-toolkit-grid">
          <article><span>↻</span><h3>Remember the regulars</h3><p>Create weekly, monthly or yearly entries. Review each due occurrence, then record or skip it.</p></article>
          <article><span>⌕</span><h3>Find that one transaction</h3><p>Search your history and narrow it by date or type, with income, expenses and transfers together.</p></article>
          <article><span>◷</span><h3>See the whole month</h3><p>Explore income sources, spending categories and payment-method breakdowns in your reports.</p></article>
          <article><span>☷</span><h3>Keep your workspace yours</h3><p>Hide optional pages in settings and bring them back whenever you need them. Your records stay.</p></article>
        </div>
      </section>
      <section className="spend-note-story" aria-labelledby="notes-title">
        <div><span className="spend-home-eyebrow">FAMILIAR COLORS. A FRESH PERSPECTIVE.</span><h2 id="notes-title">Every note has a place.<br />Every rupee has a story.</h2><p>Inspired by the colors in your everyday wallet, from chocolate brown to lavender.</p></div>
        <div className="spend-extra-notes" role="img" aria-label="Decorative bright yellow 200 rupee and stone grey 500 rupee-inspired notes">
          {[200, 500].map(value => <div className={`spend-mini-note note-${value}`} key={value} aria-hidden="true"><span className="spend-mini-note-corner">₹{value}</span><span className="spend-mini-note-symbol">₹</span><span className="spend-mini-note-name">SPENDSMART</span><strong>₹{value}</strong></div>)}
        </div>
      </section>
      <section className="spend-faq" id="home-questions" aria-labelledby="faq-title">
        <h2 id="faq-title">A few things to know.</h2>
        <details><summary>Does SpendSmart connect to my bank?</summary><p>No. Accounts help you organize manually entered records. Payment methods are labels; SpendSmart does not move money or process payments.</p></details>
        <details><summary>Are recurring expenses recorded automatically?</summary><p>You stay in control. Review a due entry and choose Record or Skip. You can pause and resume schedules.</p></details>
        <details><summary>Can I change a transaction later?</summary><p>Yes. Existing income and expense entries can be edited or deleted. Your totals update to reflect those changes.</p></details>
        <details><summary>Can I hide features I do not use?</summary><p>Yes. Workspace settings let you hide optional pages without deleting their records. Visibility preferences are saved in your current browser.</p></details>
      </section>
      <section className="spend-home-cta"><div><span className="spend-home-eyebrow">START WITH TODAY</span><h2>Your next chapter.<br />One entry at a time.</h2></div><Button component={Link} to={signedIn ? '/dashboard' : '/login'} variant="contained" size="large" endIcon={<East />}>{signedIn ? 'Back to your dashboard' : 'Start your money journal'}</Button></section>
    </main>
    <footer className="spend-home-footer"><Brand /><span>Make room for what matters.</span><span className="spend-palette" aria-label="Rupee-note-inspired colors"><i /><i /><i /><i /><i /></span></footer>
  </div>;
}
