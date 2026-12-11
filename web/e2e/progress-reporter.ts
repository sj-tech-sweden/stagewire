import type { FullConfig, FullResult, Reporter, Suite, TestCase, TestResult } from '@playwright/test/reporter';

// One line per finished test, with how far the run has come:
//
//   [658/709 92% 13:05, ~1m left] ✓ e2e/mic-plan.spec.ts:542 › a song edited in Ontime … (5.2s)
//
// Playwright's own `list` reporter numbers the lines but never says out of how many, so a CI log
// gave no idea how far a 15-minute run was. The count is of tests, not attempts: a failed attempt
// that will be retried is printed (marked "will retry") but only its last attempt counts, so the
// counter ends exactly at the total. The time left is the average so far times what remains (rough:
// the slow files are not spread evenly). Failures are repeated at the end with their error, as
// `list` did.

const MARK: Record<TestResult['status'], string> = {
  passed: '✓',
  failed: '✘',
  timedOut: '✘',
  interrupted: '✘',
  skipped: '-',
};

function clock(ms: number): string {
  const s = Math.round(ms / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

function duration(ms: number): string {
  return ms < 1000 ? `${ms}ms` : `${(ms / 1000).toFixed(1)}s`;
}

function where(test: TestCase): string {
  const file = test.location.file.replace(/^.*?(e2e\/)/, '$1');
  return `${file}:${test.location.line} › ${test.title}`;
}

class ProgressReporter implements Reporter {
  private total = 0;
  private done = 0;
  private started = Date.now();
  private failures: { test: TestCase; result: TestResult }[] = [];
  private flaky = 0;
  private skipped = 0;

  printsToStdio(): boolean {
    return true;
  }

  onBegin(config: FullConfig, suite: Suite): void {
    this.total = suite.allTests().length;
    this.started = Date.now();
    const workers = config.workers;
    console.log(`Running ${this.total} tests using ${workers} worker${workers === 1 ? '' : 's'}\n`);
  }

  onTestEnd(test: TestCase, result: TestResult): void {
    const willRetry = result.status !== 'passed' && result.status !== 'skipped' && result.retry < test.retries;
    if (!willRetry) this.done += 1;
    if (!willRetry && result.status === 'passed' && result.retry > 0) this.flaky += 1;
    if (result.status === 'skipped') this.skipped += 1;
    if (!willRetry && (result.status === 'failed' || result.status === 'timedOut' || result.status === 'interrupted'))
      this.failures.push({ test, result });

    const elapsed = Date.now() - this.started;
    const left = this.done ? (elapsed / this.done) * (this.total - this.done) : 0;
    const pct = this.total ? Math.floor((this.done * 100) / this.total) : 100;
    const eta = this.done < this.total ? `, ~${Math.max(1, Math.round(left / 60000))}m left` : '';
    const retry = result.retry ? ` (retry #${result.retry})` : '';
    const note = willRetry ? ' — will retry' : '';
    console.log(
      `[${this.done}/${this.total} ${pct}% ${clock(elapsed)}${eta}] ${MARK[result.status]} ${where(test)}${retry} (${duration(result.duration)})${note}`,
    );
  }

  onEnd(result: FullResult): void {
    const elapsed = clock(Date.now() - this.started);
    if (this.failures.length) {
      console.log(`\n${this.failures.length} failed:\n`);
      this.failures.forEach(({ test, result: r }, i) => {
        console.log(
          `  ${i + 1}) ${where(test)}${r.retry ? ` (after ${r.retry} retr${r.retry === 1 ? 'y' : 'ies'})` : ''}`,
        );
        for (const error of r.errors) {
          const text = [error.message, error.snippet].filter(Boolean).join('\n');
          console.log(
            text
              .split('\n')
              .map((line) => `     ${line}`)
              .join('\n'),
          );
        }
        console.log('');
      });
    }
    const passed = this.done - this.failures.length - this.skipped;
    console.log(
      `${result.status === 'passed' ? 'Done' : 'Finished'}: ${passed} of ${this.total} passed` +
        (this.flaky ? ` (${this.flaky} only on a retry)` : '') +
        (this.failures.length ? `, ${this.failures.length} failed` : '') +
        (this.skipped ? `, ${this.skipped} skipped` : '') +
        ` in ${elapsed}`,
    );
  }
}

export default ProgressReporter;
