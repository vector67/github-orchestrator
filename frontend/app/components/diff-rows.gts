import Component from '@glimmer/component';
import type { TOC } from '@ember/component/template-only';
import { fn } from '@ember/helper';
import { on } from '@ember/modifier';
import { service } from '@ember/service';
import FoldIcon from 'frontend/components/fold-icon';
import {
  isHeader,
  pairsOf,
  type DiffRow,
  type Expand,
} from 'frontend/data/diff-rows';
import { selectable } from 'frontend/data/selection';
import drawn from 'frontend/modifiers/drawn';
import type DiffLayoutService from 'frontend/services/diff-layout';

export interface DiffRowsSignature {
  Args: {
    rows: DiffRow[];
    reveal: (expand: Expand) => void;
    selectable?: boolean;
    selected?: (row: DiffRow) => boolean;
  };
  Blocks: { gutter: [DiffRow]; after: [DiffRow] };
}

type Numbers = 'both' | 'old' | 'new';

const SIGNS: Record<string, string> = { added: '+', removed: '-' };

function signOf(kind: string): string {
  return SIGNS[kind] ?? '';
}

function isSelected(
  selected: ((row: DiffRow) => boolean) | undefined,
  row: DiffRow,
): boolean {
  return selected?.(row) ?? false;
}

function showsOld(numbers: Numbers): boolean {
  return numbers !== 'new';
}

function showsNew(numbers: Numbers): boolean {
  return numbers !== 'old';
}

const Header: TOC<{
  Args: { row: DiffRow; reveal: (expand: Expand) => void };
}> = <template>
  <div class="diff-row hunk" data-test-row="hunk"><span
      class="expanders"
    >{{#each @row.expands key="direction" as |expand|}}<button
          type="button"
          class="expander"
          aria-label={{expand.label}}
          title={{expand.label}}
          data-test-expand={{expand.direction}}
          {{on "click" (fn @reveal expand)}}
        ><FoldIcon
            @direction={{expand.direction}}
          /></button>{{/each}}</span><span
      class="code"
      data-test-code
    >{{@row.code}}</span></div>
</template>;

const Line: TOC<{
  Element: HTMLDivElement;
  Args: {
    row: DiffRow;
    numbers: Numbers;
    selectable?: boolean;
    selected?: (row: DiffRow) => boolean;
  };
  Blocks: { default: [] };
}> = <template>
  <div
    class="diff-row {{@row.kind}}"
    data-test-row={{@row.kind}}
    data-file={{@row.file}}
    data-line={{@row.line}}
    data-hunk={{@row.hunk}}
    data-at={{@row.at}}
    data-test-end={{@row.mark}}
    data-side={{@row.side}}
    data-selected={{if (isSelected @selected @row) "1"}}
    ...attributes
  >{{#if @row.numbered}}{{#if (showsOld @numbers)}}<span
          class="ln"
          data-test-old
        >{{@row.old}}</span>{{/if}}{{#if (showsNew @numbers)}}<span
          class="ln"
          data-test-new
        >{{@row.new}}</span>{{/if}}{{/if}}{{#if @selectable}}{{#if
        (selectable @row)
      }}<button
          type="button"
          class="gutter-add"
          aria-label="comment on line {{@row.mark}}"
          data-test-add
        >+</button>{{else}}<span
          class="gutter-space"
        ></span>{{/if}}{{/if}}{{yield}}{{#if @row.numbered}}<span
        class="sign"
        aria-hidden="true"
        data-test-sign
      >{{signOf @row.kind}}</span>{{/if}}<span
      class="code"
      data-test-code
      {{drawn @row.draw @row.code}}
    ></span></div>
</template>;

export default class DiffRows extends Component<DiffRowsSignature> {
  @service declare diffLayout: DiffLayoutService;

  <template>
    {{#if this.diffLayout.split}}
      <div class="thread-diff" data-layout="split">
        {{#each (pairsOf @rows) key="@index" as |pair|}}
          {{#if pair.whole}}
            {{#if (isHeader pair.whole)}}
              <Header @row={{pair.whole}} @reveal={{@reveal}} />
            {{else}}
              <Line
                @row={{pair.whole}}
                @numbers="both"
                @selectable={{@selectable}}
                @selected={{@selected}}
              >{{yield pair.whole to="gutter"}}</Line>
              {{yield pair.whole to="after"}}
            {{/if}}
          {{else}}
            <div class="split-pair" data-test-pair>{{#if pair.left}}<Line
                  @row={{pair.left}}
                  @numbers="old"
                  @selectable={{@selectable}}
                  @selected={{@selected}}
                  data-test-half="left"
                >{{yield pair.left to="gutter"}}</Line>{{else}}<div
                  class="diff-row empty"
                  data-test-row="empty"
                  data-test-half="left"
                ></div>{{/if}}{{#if pair.right}}<Line
                  @row={{pair.right}}
                  @numbers="new"
                  @selectable={{@selectable}}
                  @selected={{@selected}}
                  data-test-half="right"
                >{{yield pair.right to="gutter"}}</Line>{{else}}<div
                  class="diff-row empty"
                  data-test-row="empty"
                  data-test-half="right"
                ></div>{{/if}}</div>
            {{#if (has-block "after")}}
              <div class="split-inline" data-test-split-inline>
                <div class="split-cell" data-test-half="left">{{#if
                    pair.left
                  }}{{yield pair.left to="after"}}{{/if}}</div>
                <div class="split-cell" data-test-half="right">{{#if
                    pair.right
                  }}{{yield pair.right to="after"}}{{/if}}</div>
              </div>
            {{/if}}
          {{/if}}
        {{/each}}
      </div>
    {{else}}
      <div class="thread-diff">
        {{#each @rows key="@index" as |row|}}
          {{#if (isHeader row)}}
            <Header @row={{row}} @reveal={{@reveal}} />
          {{else}}
            <Line
              @row={{row}}
              @numbers="both"
              @selectable={{@selectable}}
              @selected={{@selected}}
            >{{yield row to="gutter"}}</Line>
            {{yield row to="after"}}
          {{/if}}
        {{/each}}
      </div>
    {{/if}}
  </template>
}
