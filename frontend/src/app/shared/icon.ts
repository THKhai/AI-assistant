import { Component, input } from '@angular/core';

@Component({
  selector: 'app-icon',
  template: `<span class="material-symbols-rounded" aria-hidden="true">{{ name() }}</span>`,
  styles: `:host { display: inline-flex; }`,
})
export class Icon { name = input.required<string>(); }
