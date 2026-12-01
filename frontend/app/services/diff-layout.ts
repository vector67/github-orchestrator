import Service from '@ember/service';
import { tracked } from '@glimmer/tracking';
import { keep, recall } from 'frontend/data/site-data';

export type DiffLayout = 'unified' | 'split';

export const DIFF_LAYOUTS: DiffLayout[] = ['unified', 'split'];

export const DIFF_LAYOUT_NAMES: Record<DiffLayout, string> = {
  unified: 'Unified',
  split: 'Side by side',
};

const KEPT = 'diff-layout';

function recalled(): DiffLayout {
  const kept = recall(KEPT);
  return DIFF_LAYOUTS.find((one) => one === kept) ?? 'unified';
}

export default class DiffLayoutService extends Service {
  @tracked chosen: DiffLayout = recalled();

  get split(): boolean {
    return this.chosen === 'split';
  }

  choose(chosen: DiffLayout): void {
    this.chosen = chosen;
    keep(KEPT, chosen);
  }
}
