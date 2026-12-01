import Component from '@glimmer/component';
import { fn } from '@ember/helper';
import { on } from '@ember/modifier';
import { service } from '@ember/service';
import eq from 'frontend/helpers/eq';
import {
  DIFF_LAYOUTS,
  DIFF_LAYOUT_NAMES,
  type DiffLayout,
} from 'frontend/services/diff-layout';
import type DiffLayoutService from 'frontend/services/diff-layout';

const UNIFIED_LINES = [
  'context',
  'removed',
  'removed',
  'added',
  'added',
  'added',
  'context',
];

const SPLIT_SIDES = [
  ['context', 'context', 'removed', 'removed', 'empty', 'context', 'context'],
  ['context', 'context', 'added', 'added', 'added', 'context', 'context'],
];

const CHOICES = DIFF_LAYOUTS.map((layout) => ({
  layout,
  name: DIFF_LAYOUT_NAMES[layout],
  split: layout === 'split',
}));

export default class DiffLayoutPicker extends Component {
  @service declare diffLayout: DiffLayoutService;

  choose = (layout: DiffLayout) => this.diffLayout.choose(layout);

  <template>
    <fieldset class="diff-layout-picker" data-test-diff-layout-picker>
      <legend class="diff-layout-legend">How would you like to read diffs?</legend>
      <div class="diff-layout-choices">
        {{#each CHOICES key="layout" as |choice|}}
          <label
            class="diff-layout-choice"
            data-test-diff-layout-choice={{choice.layout}}
          >
            <span
              class="diff-picture"
              aria-hidden="true"
              data-test-diff-picture
            >
              {{#if choice.split}}
                {{#each SPLIT_SIDES key="@index" as |side|}}
                  <span class="diff-picture-side">
                    {{#each side key="@index" as |kind|}}
                      <i
                        class="diff-picture-line {{kind}}"
                        data-test-picture-line={{kind}}
                      ></i>
                    {{/each}}
                  </span>
                {{/each}}
              {{else}}
                <span class="diff-picture-side">
                  {{#each UNIFIED_LINES key="@index" as |kind|}}
                    <i
                      class="diff-picture-line {{kind}}"
                      data-test-picture-line={{kind}}
                    ></i>
                  {{/each}}
                </span>
              {{/if}}
            </span>
            <span class="diff-layout-name">
              <input
                type="radio"
                name="setup-diff-layout"
                value={{choice.layout}}
                checked={{eq this.diffLayout.chosen choice.layout}}
                {{on "change" (fn this.choose choice.layout)}}
              />
              {{choice.name}}
            </span>
          </label>
        {{/each}}
      </div>
      <p class="setup-said">You can change this later in the settings.</p>
    </fieldset>
  </template>
}
